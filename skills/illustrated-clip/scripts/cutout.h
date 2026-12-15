#pragma once
#include <cairo.h>
#include <algorithm>
#include <cmath>
#include <initializer_list>
#include <memory>
#include <stdexcept>

namespace cutout {
struct P {
    double x,y;
    P operator+(P b)const{return {x+b.x,y+b.y};}
    P operator-(P b)const{return {x-b.x,y-b.y};}
    P operator*(double s)const{return {x*s,y*s};}
};
inline double unit(double x){return std::clamp(x,0.,1.);}
inline double ease(double t,double a,double b){double u=unit((t-a)/(b-a));return u*u*(3-2*u);}
inline P blend(P a,P b,double u){return a+(b-a)*u;}
inline double len(P a){return std::hypot(a.x,a.y);}
// Два звена сходятся в локте или колене. Угол зависит от расстояния
// до опоры, поэтому конечность сгибается даже при неподвижной кисти.
inline P hinge(P from,P to,double half,double bend){
    P v=to-from;
    double L=std::max(1.,len(v));
    return (from+to)*.5+P{-v.y/L,v.x/L}*(bend*std::sqrt(std::max(0.,half*half-L*L*.25)));
}
struct Mark {double t;P p;};
inline P key(double t,std::initializer_list<Mark> list){
    if(!list.size())throw std::invalid_argument("Нужен хотя бы один ключ");
    Mark prev=*list.begin();
    if(t<=prev.t)return prev.p;
    for(auto m:list){
        if(t<=m.t)return blend(prev.p,m.p,ease(t,prev.t,m.t));
        prev=m;
    }
    return prev.p;
}
inline double pulse(double f,double a,double peak,double b){
    return ease(f,a,peak)*ease(f,b,peak);
}
// Пики задаются в кадрах мастера. Перекрывающиеся слоги не суммируются.
inline double syllable(double f,std::initializer_list<int> peaks,double before=3,double after=4){
    if(!(before>0 && after>0))throw std::invalid_argument("Проверьте длительность слога");
    double opening=0;
    for(int peak:peaks)opening=std::max(opening,pulse(f,peak-before,peak,peak+after));
    return opening;
}

// Масштаб устройства сохраняет систему координат масок, включая вырезку из листа.
inline void density(cairo_surface_t* surface,int width,int height){
    if(cairo_surface_status(surface) || cairo_surface_get_type(surface)!=CAIRO_SURFACE_TYPE_IMAGE ||
       width<=0 || height<=0)throw std::invalid_argument("Проверьте рисунок и логический размер");
    double x=double(cairo_image_surface_get_width(surface))/width;
    double y=double(cairo_image_surface_get_height(surface))/height;
    if(!(x>0 && x==y))throw std::invalid_argument("Изменены пропорции слоя");
    cairo_surface_set_device_scale(surface,x,y);
}

// Маска задаётся в координатах исходника. Привязка вдоль оси и толщина независимы.
template<class Mask>
void part(cairo_t* c,cairo_surface_t* src,Mask mask,P a,P b,P start,P end,double width=1){
    P v=b-a,d=end-start;
    if(!(len(v)>0 && len(d)>0 && width>0))
        throw std::invalid_argument("Нужны разные опорные точки и положительная ширина");
    cairo_save(c);
    cairo_translate(c,start.x,start.y);
    cairo_rotate(c,std::atan2(d.y,d.x));
    cairo_scale(c,len(d)/len(v),width);
    cairo_rotate(c,-std::atan2(v.y,v.x));
    cairo_translate(c,-a.x,-a.y);
    cairo_new_path(c);mask(c);cairo_clip(c);
    cairo_set_source_surface(c,src,0,0);
    cairo_paint(c);cairo_restore(c);
}

inline void patchAt(cairo_t* c,cairo_surface_t* src,P dst,P radii,P from,double alpha=1){
    if(!(radii.x>0 && radii.y>0))throw std::invalid_argument("Проверьте радиусы маски");
    cairo_save(c);
    cairo_set_source_surface(c,src,dst.x-from.x,dst.y-from.y);
    cairo_translate(c,dst.x,dst.y);cairo_scale(c,radii.x,radii.y);
    auto mask=cairo_pattern_create_radial(0,0,.68,0,0,1);
    cairo_pattern_add_color_stop_rgba(mask,0,0,0,0,unit(alpha));
    cairo_pattern_add_color_stop_rgba(mask,1,0,0,0,0);
    cairo_mask(c,mask);cairo_pattern_destroy(mask);cairo_restore(c);
}

// Нумерация с нуля по строкам. Обрезка защищает от соседних фаз.
inline void cel(cairo_t* c,cairo_surface_t* sheet,int columns,int rows,int id,P dst,double alpha=1){
    double sx,sy;
    cairo_surface_get_device_scale(sheet,&sx,&sy);
    int w=cairo_image_surface_get_width(sheet),h=cairo_image_surface_get_height(sheet);
    if(columns<1 || rows<1 || id<0 || id/columns>=rows || !w || !h || w%columns || h%rows)
        throw std::invalid_argument("Проверьте сетку и номер фазы");
    auto tile=cairo_surface_create_for_rectangle(sheet,(id%columns)*(w/columns)/sx,
                                                  (id/columns)*(h/rows)/sy,w/columns/sx,h/rows/sy);
    cairo_save(c);cairo_set_source_surface(c,tile,dst.x,dst.y);
    cairo_paint_with_alpha(c,unit(alpha));cairo_restore(c);
    cairo_surface_destroy(tile);
}

// Обратная выборка по вертикали. Функция получает координаты исходных пикселей
// и может менять непрозрачность. Читаем обе строки только внутри поверхности.
template<class SourceY>
void shiftDetail(cairo_t* c,cairo_surface_t* src,int x0,int y0,int w,int h,SourceY sourceY){
    int width=cairo_image_surface_get_width(src),height=cairo_image_surface_get_height(src);
    auto format=cairo_image_surface_get_format(src);
    double sx,sy;
    cairo_surface_get_device_scale(src,&sx,&sy);
    if(cairo_surface_status(src) || (format!=CAIRO_FORMAT_ARGB32 && format!=CAIRO_FORMAT_RGB24) ||
       sx!=1 || sy!=1 || x0<0 || y0<0 || w<=0 || h<=0 || x0>width-w || y0>height-h)
        throw std::invalid_argument("Нужна область внутри исходного RGB24 или ARGB32 в масштабе 1:1");
    cairo_surface_flush(src);
    auto pixels=cairo_image_surface_get_data(src);
    int stride=cairo_image_surface_get_stride(src);
    std::unique_ptr<cairo_surface_t,decltype(&cairo_surface_destroy)> area(
        cairo_image_surface_create(CAIRO_FORMAT_ARGB32,w,h),cairo_surface_destroy);
    if(cairo_surface_status(area.get()))throw std::runtime_error("Не удалось создать слой");
    auto out=cairo_image_surface_get_data(area.get());
    for(int y=y0;y<y0+h;y++){
        for(int x=x0;x<x0+w;x++){
            double alpha=1,row=sourceY(x,y,alpha);
            if(!std::isfinite(row) || !std::isfinite(alpha))
                throw std::invalid_argument("Некорректное смещение пикселя");
            row=std::clamp(row,0.,double(height-1));
            int top=int(row),bottom=std::min(top+1,height-1);
            auto p=pixels+std::size_t(top)*stride+4*x;
            auto q=pixels+std::size_t(bottom)*stride+4*x;
            for(int i=0;i<4;i++){
                double value=p[i]+(row-top)*(q[i]-p[i]);
                if(format==CAIRO_FORMAT_RGB24 && i==3)value=255;
                *out++=std::round(unit(alpha)*value);
            }
        }
    }
    cairo_surface_mark_dirty(area.get());
    cairo_save(c);cairo_set_source_surface(c,area.get(),x0,y0);cairo_paint(c);cairo_restore(c);
}
} // namespace cutout
