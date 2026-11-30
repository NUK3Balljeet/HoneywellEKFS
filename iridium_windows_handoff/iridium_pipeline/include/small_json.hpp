#pragma once
// Strict JSON reading for acquisition sidecars. Numeric tokens stay text until
// explicitly converted: Unix nanoseconds must NEVER pass through a double.
#include <cctype>
#include <fstream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
namespace smalljson {
using namespace std;
struct Value {
    enum Kind { Object,Array,String,Number,Boolean,Null } kind=Null;
    string text;
    map<string,Value> fields;
    vector<Value> items;
    const Value* find(const string& key) const {auto i=fields.find(key);return i==fields.end()?nullptr:&i->second;}
};
class Parser {
    const string& source;size_t at=0;
    [[noreturn]] void fail()const{throw runtime_error("Malformed JSON near byte "+to_string(at));}
    void space(){while(at<source.size()&&isspace(static_cast<unsigned char>(source[at])))++at;}
    bool take(char c){space();if(at<source.size()&&source[at]==c){++at;return true;}return false;}
    unsigned hex4(){unsigned n=0;for(int i=0;i<4;++i){if(at>=source.size())fail();char c=source[at++];n*=16;
        if(c>='0'&&c<='9')n+=c-'0';else if(c>='a'&&c<='f')n+=c-'a'+10;else if(c>='A'&&c<='F')n+=c-'A'+10;else fail();}return n;}
    string stringValue(){
        if(!take('"'))fail();
        string out;
        while(at<source.size()){
            unsigned char c=source[at++];if(c=='"')return out;if(c<32)fail();
            if(c!='\\'){out+=char(c);continue;}if(at>=source.size())fail();c=source[at++];
            switch(c){case '"':case '\\':case '/':out+=char(c);break;case 'b':out+='\b';break;case 'f':out+='\f';break;
            case 'n':out+='\n';break;case 'r':out+='\r';break;case 't':out+='\t';break;case 'u':{
                unsigned cp=hex4();if(cp>=0xd800&&cp<=0xdbff){if(at+2>source.size()||source[at++]!='\\'||source[at++]!='u')fail();
                    unsigned low=hex4();if(low<0xdc00||low>0xdfff)fail();cp=0x10000+((cp-0xd800)<<10)+(low-0xdc00);}
                else if(cp>=0xdc00&&cp<=0xdfff)fail();
                if(cp<128)out+=char(cp);else if(cp<2048){out+=char(0xc0|(cp>>6));out+=char(0x80|(cp&63));}
                else if(cp<65536){out+=char(0xe0|(cp>>12));out+=char(0x80|((cp>>6)&63));out+=char(0x80|(cp&63));}
                else{out+=char(0xf0|(cp>>18));out+=char(0x80|((cp>>12)&63));out+=char(0x80|((cp>>6)&63));out+=char(0x80|(cp&63));}break;}
            default:fail();}
        }fail();
    }
    Value value(unsigned depth){
        if(depth>64)fail();
        space();if(at>=source.size())fail();Value v;
        if(take('{')){v.kind=Value::Object;if(take('}'))return v;do{string key=stringValue();if(!take(':'))fail();
            if(!v.fields.emplace(key,value(depth+1)).second)throw runtime_error("Duplicate JSON key: "+key);
        }while(take(','));if(!take('}'))fail();return v;}
        if(take('[')){v.kind=Value::Array;if(take(']'))return v;do{v.items.push_back(value(depth+1));}while(take(','));if(!take(']'))fail();return v;}
        if(source[at]=='"'){v.kind=Value::String;v.text=stringValue();return v;}
        for(const string literal:{"true","false","null"})if(source.compare(at,literal.size(),literal)==0){at+=literal.size();v.kind=literal=="null"?Value::Null:Value::Boolean;v.text=literal;return v;}
        v.kind=Value::Number;const size_t begin=at;if(source[at]=='-')++at;
        if(at>=source.size())fail();
        if(source[at]=='0')++at;else{if(source[at]<'1'||source[at]>'9')fail();while(at<source.size()&&isdigit(static_cast<unsigned char>(source[at])))++at;}
        if(at<source.size()&&source[at]=='.'){++at;size_t first=at;while(at<source.size()&&isdigit(static_cast<unsigned char>(source[at])))++at;if(at==first)fail();}
        if(at<source.size()&&(source[at]=='e'||source[at]=='E')){++at;if(at<source.size()&&(source[at]=='+'||source[at]=='-'))++at;
            size_t first=at;while(at<source.size()&&isdigit(static_cast<unsigned char>(source[at])))++at;if(at==first)fail();}
        v.text=source.substr(begin,at-begin);return v;
    }
public:
    explicit Parser(const string& s):source(s){}
    Value parse(){auto v=value(0);space();if(at!=source.size())fail();return v;}
};
inline Value read(const string& path){ifstream in(path);if(!in)throw runtime_error("Cannot read JSON: "+path);ostringstream out;out<<in.rdbuf();
    if(in.bad())throw runtime_error("JSON read failed: "+path);
    const string s=out.str();return Parser(s).parse();}
inline string quote(const string& s){ostringstream out;out<<'"';for(unsigned char c:s){
    if(c=='"'||c=='\\')out<<'\\'<<char(c);else if(c=='\n')out<<"\\n";else if(c=='\r')out<<"\\r";else if(c=='\t')out<<"\\t";
    else if(c<32){const char* digits="0123456789abcdef";out<<"\\u00"<<digits[c>>4]<<digits[c&15];}else out<<char(c);
    }out<<'"';return out.str();}
}
