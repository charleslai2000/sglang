#include "common.h"
#include "llama.h"
#include "arg.h"
#include "log.h"
#include <algorithm>
#include <fstream>
#include <iostream>
#include <sstream>
#include <vector>

struct Capture { std::ofstream data; std::string filter; };
static bool capture_cb(ggml_tensor *t, bool ask, void *ud) {
    auto *c=static_cast<Capture*>(ud);
    if(ask) return true;
    if(std::string(t->name).find("l_out-" )!=std::string::npos && !ggml_is_quantized(t->type)) {
        size_t n=ggml_nbytes(t); std::vector<uint8_t> b(n);
        if(!ggml_backend_buffer_is_host(t->buffer)) ggml_backend_tensor_get(t,b.data(),0,n);
        else std::copy_n(static_cast<const uint8_t*>(t->data),n,b.data());
        uint32_t name_len=(uint32_t)std::string(t->name).size(); int32_t type=(int32_t)t->type;
        c->data.write((char*)&name_len,sizeof(name_len)); c->data.write(t->name,name_len);
        c->data.write((char*)&type,sizeof(type)); c->data.write((char*)t->ne,sizeof(t->ne));
        uint64_t bytes=n; c->data.write((char*)&bytes,sizeof(bytes)); c->data.write((char*)b.data(),n);
    }
    return true;
}
int main(int argc,char**argv){
 common_params p; common_init(); p.warmup=false;
 if(!common_params_parse(argc,argv,p,LLAMA_EXAMPLE_DEBUG)) return 2;
 llama_backend_init(); llama_numa_init(p.numa);
 Capture c; c.filter=""; c.data.open(p.logits_output_dir,std::ios::binary); if(!c.data)return 3;
 p.cb_eval=capture_cb; p.cb_eval_user_data=&c;
 auto init=common_init_from_params(p); auto*m=init->model(); auto*ctx=init->context(); if(!m||!ctx)return 4;
 std::istringstream token_stream(p.prompt); std::vector<llama_token> toks; int token_id; while(token_stream>>token_id) toks.push_back(token_id); if(toks.empty())return 5;
 auto batch=common_batch_get_one(ctx,toks); if(llama_process(ctx,LLAMA_PROCESS_TYPE_DECODE,batch.get()))return 6;
 const float*l=llama_get_logits_ith(ctx,(int)toks.size()-1); int n=llama_vocab_n_tokens(llama_model_get_vocab(m)); if(!l||n!=262144)return 7;
 c.data.write((char*)&n,sizeof(n)); c.data.write((char*)l,(size_t)n*sizeof(float)); c.data.close();
 std::cout<<"tokens="<<toks.size()<<" vocab="<<n<<" output="<<p.logits_output_dir<<"\n"; llama_backend_free(); return 0;
}
