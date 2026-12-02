// T021 — teacher-forced log-probability scorer for the llama.cpp reference arm.
//
// llama-server deliberately rejects `echo` ("Only no echo is supported"), so a
// loglikelihood metric such as TruthfulQA MC2 cannot be obtained over its HTTP
// API. This tool scores the same sequences the other arms score, using the very
// library the reference server runs: tokenise with the model's own vocabulary,
// decode once with logits for every position, and report log p(token_i | < i)
// for the requested suffix.
//
//   t021_score -m model.gguf [-ngl 99] -f in.jsonl -o out.jsonl
//   in : {"id": "...", "prompt": "...", "targets": ["...", ...]}
//   out: {"id": "...", "n_prompt": P, "targets": [{"n": T, "ll": -12.34}, ...]}
//
// `ll` is the sum of log-probabilities of the target tokens given the prompt,
// i.e. exactly what an OpenAI `echo=true, logprobs=1` request would sum.

#include "llama.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

// --- minimal JSON reading for the three fields we need ----------------------
static std::string json_unescape(const std::string & s) {
    std::string out;
    out.reserve(s.size());
    for (size_t i = 0; i < s.size(); ++i) {
        if (s[i] != '\\' || i + 1 >= s.size()) { out += s[i]; continue; }
        char c = s[++i];
        switch (c) {
            case 'n': out += '\n'; break;
            case 't': out += '\t'; break;
            case 'r': out += '\r'; break;
            case 'b': out += '\b'; break;
            case 'f': out += '\f'; break;
            case '"': out += '"'; break;
            case '\\': out += '\\'; break;
            case '/': out += '/'; break;
            case 'u': {
                // \uXXXX -> UTF-8 (surrogates handled by the caller's encoding)
                if (i + 4 >= s.size()) break;
                unsigned cp = std::stoul(s.substr(i + 1, 4), nullptr, 16);
                i += 4;
                if (cp < 0x80) {
                    out += static_cast<char>(cp);
                } else if (cp < 0x800) {
                    out += static_cast<char>(0xC0 | (cp >> 6));
                    out += static_cast<char>(0x80 | (cp & 0x3F));
                } else {
                    out += static_cast<char>(0xE0 | (cp >> 12));
                    out += static_cast<char>(0x80 | ((cp >> 6) & 0x3F));
                    out += static_cast<char>(0x80 | (cp & 0x3F));
                }
                break;
            }
            default: out += c;
        }
    }
    return out;
}

// Extract the value of "key" that is a JSON string, starting the search at `from`.
static bool json_string_field(const std::string & line, const std::string & key, size_t from, std::string & out, size_t & end) {
    const std::string pat = "\"" + key + "\"";
    size_t p = line.find(pat, from);
    if (p == std::string::npos) return false;
    p = line.find(':', p + pat.size());
    if (p == std::string::npos) return false;
    ++p;
    while (p < line.size() && (line[p] == ' ' || line[p] == '\t')) ++p;
    if (p >= line.size() || line[p] != '"') return false;
    ++p;
    std::string raw;
    while (p < line.size()) {
        if (line[p] == '\\' && p + 1 < line.size()) { raw += line[p]; raw += line[p + 1]; p += 2; continue; }
        if (line[p] == '"') break;
        raw += line[p++];
    }
    out = json_unescape(raw);
    end = p;
    return true;
}

static bool json_string_array(const std::string & line, const std::string & key, std::vector<std::string> & out) {
    // find "<key>" then the '[' that follows its ':'
    const std::string pat = "\"" + key + "\"";
    size_t k = line.find(pat);
    if (k == std::string::npos) return false;
    k = line.find(':', k + pat.size());
    if (k == std::string::npos) return false;
    size_t p = line.find('[', k);
    if (p == std::string::npos) return false;
    ++p;
    while (p < line.size()) {
        while (p < line.size() && (line[p] == ' ' || line[p] == ',' || line[p] == '\n')) ++p;
        if (p >= line.size() || line[p] == ']') break;
        if (line[p] != '"') return false;
        ++p;
        std::string raw;
        while (p < line.size()) {
            if (line[p] == '\\' && p + 1 < line.size()) { raw += line[p]; raw += line[p + 1]; p += 2; continue; }
            if (line[p] == '"') break;
            raw += line[p++];
        }
        out.push_back(json_unescape(raw));
        ++p;
    }
    return true;
}

static std::string json_escape(const std::string & s) {
    std::string out;
    for (char c : s) {
        if (c == '"' || c == '\\') { out += '\\'; out += c; }
        else if (c == '\n') out += "\\n";
        else out += c;
    }
    return out;
}

// --- scoring ---------------------------------------------------------------
struct scorer {
    llama_model *   model = nullptr;
    llama_context * ctx   = nullptr;
    const llama_vocab * vocab = nullptr;
    int n_vocab = 0;

    bool load(const char * path, int ngl, int n_ctx) {
        llama_model_params mp = llama_model_default_params();
        mp.n_gpu_layers = ngl;
        // mmap is the default for models loaded from a file
        model = llama_model_load_from_file(path, mp);
        if (!model) return false;
        vocab = llama_model_get_vocab(model);
        n_vocab = llama_vocab_n_tokens(vocab);
        llama_context_params cp = llama_context_default_params();
        cp.n_ctx = n_ctx;
        cp.n_batch = n_ctx;
        cp.n_ubatch = n_ctx;
        cp.n_seq_max = 1;
        ctx = llama_init_from_model(model, cp);
        return ctx != nullptr;
    }

    std::vector<llama_token> tokenize(const std::string & text) {
        int n = -llama_tokenize(vocab, text.data(), static_cast<int32_t>(text.size()), nullptr, 0, false, true);
        std::vector<llama_token> out(n);
        int got = llama_tokenize(vocab, text.data(), static_cast<int32_t>(text.size()), out.data(), n, false, true);
        if (got < 0) out.clear();
        else out.resize(got);
        return out;
    }

    // sum of log p(target tokens | prompt)
    bool score(const std::string & prompt, const std::string & target, double & ll, int & n_prompt, int & n_target) {
        std::vector<llama_token> pt = tokenize(prompt);
        std::vector<llama_token> tt = tokenize(target);
        n_prompt = static_cast<int>(pt.size());
        n_target = static_cast<int>(tt.size());
        if (pt.empty() || tt.empty()) return false;
        std::vector<llama_token> all = pt;
        all.insert(all.end(), tt.begin(), tt.end());
        if (static_cast<int>(all.size()) >= n_ctx_limit) return false;

        llama_memory_clear(llama_get_memory(ctx), true);
        llama_batch batch = llama_batch_init(static_cast<int32_t>(all.size()), 0, 1);
        for (int i = 0; i < static_cast<int>(all.size()); ++i) {
            batch.token[i]    = all[i];
            batch.pos[i]      = i;
            batch.n_seq_id[i] = 1;
            batch.seq_id[i][0] = 0;
            batch.logits[i]   = 1;
        }
        batch.n_tokens = static_cast<int32_t>(all.size());
        if (llama_decode(ctx, batch) != 0) { llama_batch_free(batch); return false; }

        ll = 0.0;
        for (int i = n_prompt; i < static_cast<int>(all.size()); ++i) {
            const float * logits = llama_get_logits_ith(ctx, i - 1);
            if (!logits) { llama_batch_free(batch); return false; }
            double mx = -1e30;
            for (int v = 0; v < n_vocab; ++v) mx = std::max<double>(mx, logits[v]);
            double sum = 0.0;
            for (int v = 0; v < n_vocab; ++v) sum += std::exp(logits[v] - mx);
            const double lse = mx + std::log(sum);
            ll += static_cast<double>(logits[all[i]]) - lse;
        }
        llama_batch_free(batch);
        return true;
    }

    int n_ctx_limit = 4096;
};

int main(int argc, char ** argv) {
    std::string model_path, in_path, out_path;
    int ngl = 99, n_ctx = 4096;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "-m" && i + 1 < argc) model_path = argv[++i];
        else if (a == "-f" && i + 1 < argc) in_path = argv[++i];
        else if (a == "-o" && i + 1 < argc) out_path = argv[++i];
        else if (a == "-ngl" && i + 1 < argc) ngl = std::stoi(argv[++i]);
        else if (a == "-c" && i + 1 < argc) n_ctx = std::stoi(argv[++i]);
    }
    if (model_path.empty() || in_path.empty() || out_path.empty()) {
        std::fprintf(stderr, "usage: %s -m model.gguf -f in.jsonl -o out.jsonl [-ngl 99] [-c 4096]\n", argv[0]);
        return 2;
    }

    llama_backend_init();
    scorer sc;
    sc.n_ctx_limit = n_ctx;
    if (!sc.load(model_path.c_str(), ngl, n_ctx)) {
        std::fprintf(stderr, "failed to load model\n");
        return 1;
    }

    std::ifstream in(in_path);
    std::ofstream out(out_path);
    if (!in || !out) { std::fprintf(stderr, "cannot open input/output\n"); return 1; }

    std::string line;
    long done = 0, failed = 0;
    while (std::getline(in, line)) {
        if (line.find_first_not_of(" \t\r\n") == std::string::npos) continue;
        std::string id, prompt;
        size_t end = 0;
        if (!json_string_field(line, "id", 0, id, end) ||
            !json_string_field(line, "prompt", end, prompt, end)) {
            std::fprintf(stderr, "bad input line\n");
            ++failed;
            continue;
        }
        std::vector<std::string> targets;
        if (!json_string_array(line, "targets", targets)) {
            std::fprintf(stderr, "bad targets\n");
            ++failed;
            continue;
        }
        out << "{\"id\":\"" << json_escape(id) << "\",\"scores\":[";
        for (size_t t = 0; t < targets.size(); ++t) {
            double ll = 0.0;
            int np = 0, nt = 0;
            bool ok = sc.score(prompt, targets[t], ll, np, nt);
            if (t) out << ",";
            out << "{\"n_prompt\":" << np << ",\"n_target\":" << nt
                << ",\"ok\":" << (ok ? "true" : "false")
                << ",\"ll\":" << (ok ? ll : 0.0) << "}";
        }
        out << "]}\n";
        out.flush();
        if (++done % 50 == 0) std::fprintf(stderr, "  scored %ld items\n", done);
    }
    std::fprintf(stderr, "done: %ld items, %ld failed\n", done, failed);
    llama_free(sc.ctx);
    llama_model_free(sc.model);
    llama_backend_free();
    return 0;
}
