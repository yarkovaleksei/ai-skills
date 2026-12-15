#include "cutout.h"
#include <cassert>
#include <cstdint>
using namespace cutout;

int main(){
    auto src=cairo_image_surface_create(CAIRO_FORMAT_ARGB32,4,2);
    auto dst=cairo_image_surface_create(CAIRO_FORMAT_ARGB32,4,2);
    auto c=cairo_create(dst);
    auto p=reinterpret_cast<uint32_t*>(cairo_image_surface_get_data(src));
    for(int i=0;i<8;i++)p[i]=i%4<2?0xffff0000:0xff0000ff;
    cairo_surface_mark_dirty(src);
    auto pixel=[&](int i){
        cairo_surface_flush(dst);
        return reinterpret_cast<uint32_t*>(cairo_image_surface_get_data(dst))[i];
    };
    auto rect=[](cairo_t* ctx){cairo_rectangle(ctx,0,0,2,2);};
    part(c,src,rect,{0,0},{2,0},{2,0},{4,0});
    assert(pixel(0)==0 && pixel(2)==0xffff0000);
    try {part(c,src,rect,{0,0},{0,0},{2,0},{4,0});assert(false);}
    catch(const std::invalid_argument&) {}
    cel(c,src,2,1,1,{0,0});
    assert(pixel(0)==0xff0000ff && pixel(2)==0xffff0000);
    patchAt(c,src,{.5,.5},{1,1},{.5,.5});
    assert(pixel(0)==0xffff0000 && pixel(1)==0xff0000ff);
    p[4]=0xff00ff00;cairo_surface_mark_dirty(src);
    shiftDetail(c,src,0,0,4,2,[](int,int y,double&){return y==0?.5:99.;});
    assert(pixel(0)==0xff808000 && pixel(4)==0xff00ff00);
    try {shiftDetail(c,src,3,0,4,2,[](int,int,double&){return 0.;});assert(false);}
    catch(const std::invalid_argument&) {}
    density(src,2,1);
    cel(c,src,2,1,1,{0,0});
    assert(pixel(0)==0xff0000ff);
    assert(syllable(20,{20,21})==1 && syllable(10,{20})==0);
    assert(key(1,{{0,{0,0}},{2,{4,0}}}).x==2);
    assert(!cairo_status(c));
    cairo_destroy(c);cairo_surface_destroy(dst);cairo_surface_destroy(src);
}
