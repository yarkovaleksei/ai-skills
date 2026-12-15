// Учебная сцена на 50 кадров. Две руки передают коробку. Все точки в поле 800 × 450.
#include "cutout.h"
#include <iostream>
#include <string>
using namespace cutout;

void draw(cairo_t* c, double f){
    cairo_set_source_rgb(c,.97,.92,.79);cairo_paint(c);
    // В интервале 20–28 обе кисти связаны с одной траекторией коробки.
    P box=key(f,{{0,{270,240}},{20,{400,210}},{28,{400,218}},{49,{530,218}}});
    double release=ease(f,28,44),reach=ease(f,5,20);
    P left=blend(box+P{-67,0},{202,308},release);
    P right=blend({598,308},box+P{67,0},reach);
    cairo_set_line_cap(c,CAIRO_LINE_CAP_ROUND);
    auto arm=[&](P shoulder,P wrist,double bend){
        P elbow=hinge(shoulder,wrist,122,bend);
        cairo_set_source_rgb(c,.12,.28,.32);
        cairo_set_line_width(c,44);
        cairo_move_to(c,shoulder.x,shoulder.y);cairo_line_to(c,elbow.x,elbow.y);
        cairo_line_to(c,wrist.x,wrist.y);cairo_stroke(c);
        cairo_set_source_rgb(c,.80,.43,.27);
        cairo_arc(c,wrist.x,wrist.y,25,0,2*M_PI);cairo_fill(c);
    };
    arm({115,169},left,1);arm({685,169},right,-1);
    // Ладони позади, большие пальцы поверх коробки.
    cairo_set_source_rgb(c,.76,.22,.11);
    cairo_rectangle(c,box.x-65,box.y-50,130,100);cairo_fill(c);
    cairo_set_source_rgb(c,.97,.76,.26);
    cairo_rectangle(c,box.x-10,box.y-50,20,100);cairo_fill(c);
    cairo_set_source_rgb(c,.98,.65,.43);cairo_set_line_width(c,17);
    for(P hand:{left,right}){
        cairo_move_to(c,hand.x,hand.y);
        cairo_line_to(c,hand.x+(hand.x<box.x?22:-22),hand.y-12);cairo_stroke(c);
    }
}

int main(int argc,char** argv) try {
    if(argc!=4 || std::string(argv[1])!="--stream")return 1;
    auto image=cairo_image_surface_create(CAIRO_FORMAT_ARGB32,std::stoi(argv[2]),std::stoi(argv[3]));
    density(image,800,450);
    auto c=cairo_create(image);
    int id,frame;
    while(std::cin>>id>>frame){
        draw(c,frame);
        if(cairo_status(c))throw std::runtime_error(cairo_status_to_string(cairo_status(c)));
        cairo_surface_flush(image);
        std::cout.write(reinterpret_cast<char*>(cairo_image_surface_get_data(image)),
                        cairo_image_surface_get_stride(image)*cairo_image_surface_get_height(image));
    }
    cairo_destroy(c);cairo_surface_destroy(image);
    return std::cin.eof() && std::cout ? 0 : 1;
} catch(const std::exception& e){
    std::cerr << e.what() << '\n';
    return 1;
}
