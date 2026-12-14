// Прозрачный слой в координатах 800 × 450. Поза зависит только от времени сцены.
#include <cairo.h>
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <string>
using namespace std;
namespace fs=std::filesystem;
cairo_t* c;
constexpr double pi=M_PI;
struct P {
    double x,y;
    P operator+(P b)const{return {x+b.x,y+b.y};}
    P operator-(P b)const{return {x-b.x,y-b.y};}
    P operator*(double s)const{return {x*s,y*s};}
};
double unit(double x){return clamp(x,0.,1.);}
double ease(double t,double a,double b){double u=unit((t-a)/(b-a));return u*u*(3-2*u);}
P blend(P a,P b,double u){return a+(b-a)*u;}
double len(P a){return hypot(a.x,a.y);}
void color(int rgb,double a=1){
    cairo_set_source_rgba(c,((rgb>>16)&255)/255.,((rgb>>8)&255)/255.,(rgb&255)/255.,a);
}
void dot(P p,double rx,double ry,double ang=0){
    cairo_save(c);cairo_translate(c,p.x,p.y);cairo_rotate(c,ang);
    cairo_scale(c,rx,ry);cairo_arc(c,0,0,1,0,2*pi);cairo_fill(c);cairo_restore(c);
}
void line(P a,P b,double w){
    cairo_move_to(c,a.x,a.y);cairo_line_to(c,b.x,b.y);cairo_set_line_width(c,w);
    cairo_set_line_cap(c,CAIRO_LINE_CAP_ROUND);cairo_stroke(c);
}
constexpr int ink=0x0d1832,eye=0xb6daf9;
// Два звена сходятся в локте или колене. Угол зависит от расстояния
// до опоры, поэтому конечность сгибается даже при неподвижной кисти.
P hinge(P from,P to,double half,double bend){
    P v=to-from;
    double L=max(1.,len(v));
    return (from+to)*.5+P{-v.y/L,v.x/L}*(bend*sqrt(max(0.,half*half-L*L*.25)));
}
struct Mark {double t;P p;};
P key(double t,initializer_list<Mark> list){
    Mark prev=*list.begin();
    if(t<=prev.t)return prev.p;
    for(auto m:list){
        if(t<=m.t)return blend(prev.p,m.p,ease(t,prev.t,m.t));
        prev=m;
    }
    return prev.p;
}
void arm(P a,P el,P h,bool open=false){
    color(ink);line(a,el,6.1);line(el,h,5.1);dot(h,5.1,4.6);
    if(open){
        double dir=atan2(h.y-el.y,h.x-el.x);
        for(int i=-2;i<=2;++i){
            double angle=dir+i*.56;
            line(h,h+P{cos(angle),sin(angle)}*(10-abs(i)),2.55);
        }
    }
}
void leg(P hip,P knee,P heel,double angle){
    color(ink);line(hip,knee,10);line(knee,heel,6.9);
    P toe={cos(angle),sin(angle)};
    dot(heel+toe*5,10,4.6,angle);line(heel,heel+toe*13,6.6);
    dot(heel+toe*13,4.5,4.3);
}
void arc(P p,P control,P end,double width){
    cairo_move_to(c,p.x,p.y);
    cairo_curve_to(c,control.x,control.y,control.x,control.y,end.x,end.y);
    cairo_set_line_width(c,width);cairo_set_line_cap(c,CAIRO_LINE_CAP_ROUND);cairo_stroke(c);
}
// Один и тот же чуб, нос и широкая улыбка видны во всех ракурсах.
// Пряди отстают от головы при торможении, зрачки опережают поворот.
void head(P p,double facing,double tilt,double wind,double gaze,double blink,double grin){
    cairo_save(c);cairo_translate(c,p.x,p.y);cairo_rotate(c,tilt);
    color(ink);
    for(int i=0;i<12;i++){
        double a=pi*.95+i*.317+.06*sin(i*7.);
        P v={cos(a),sin(a)},perp={-v.y,v.x};
        P base=v*14,tip=v*(23+4*sin(i*7.5))+perp*(5+4*sin(i*6.9))+P{wind,0};
        P ctl=v*(24+2*sin(i*7.5))+perp*(-4)+P{wind*.55,0};
        cairo_move_to(c,base.x,base.y);
        cairo_curve_to(c,ctl.x,ctl.y,ctl.x,ctl.y,tip.x,tip.y);
        ctl=ctl*.76+tip*.24;
        cairo_curve_to(c,ctl.x,ctl.y,base.x+perp.x*6,base.y+perp.y*6,base.x,base.y);
        cairo_fill(c);
    }
    dot({0,0},18.7,18.3);
    dot({facing*16,1},4+abs(facing)*4.5,3.8,.12*facing);
    cairo_translate(c,8*facing,0);cairo_scale(c,1-.28*abs(facing),1);
    for(int j:{-1,1}){
        double x=j*6.4;
        color(eye);
        if(blink>.62)arc({x-4,-3},{x,-7},{x+4,-3},1.7);
        else{
            dot({x,-4},5.7,6.35*(1.-blink),j*.13);
            color(ink);dot({x+gaze*2.7,-5.7},2.45,3);
        }
    }
    color(eye);
    if(grin<.15)dot({1,7},3,4);
    else{
        double w=7+grin*5;
        cairo_move_to(c,-w,4);
        cairo_curve_to(c,-4,7,5,7,w,3);
        cairo_curve_to(c,7,10+6*grin,-6,10+5*grin,-w,4);
        cairo_fill(c);
    }
    cairo_restore(c);
}
void body(P hip,P shoulder,P face){
    color(ink);line(hip,shoulder,21);
    dot(hip,13,11);dot(shoulder,13.3,10);
    line(shoulder,face,11);
}
void dust(P where,double t,double dir){
    if(t<0||t>.46)return;
    for(int i=0;i<7;i++){
        double u=unit(t/(.29+i*.028));
        color(ink,.83*(1-u));
        dot(where+P{dir*u*(19+8*i),-4*u*(1-u)*(10+i*3.)},1.4+i*.29,1.3+i*.16,i);
    }
}
void runAlong(double r){
    // Два шага за музыкальную долю. В конце разбега герой проскальзывает
    // вперёд и только потом замечает опору.
    double phase=2*pi*r/.534;
    if(r<0)return;
    double start=unit(r/1.76),brake=ease(r,1.69,2.30),turn=ease(r,2.31,2.67);
    double stride=1-brake;
    double entry=98*(1-ease(r,0,.60));
    P floor={398+261*start+24*brake,494-153*start-20*brake+entry};
    P hip=floor+P{0,-65+7*brake-8*abs(sin(phase))*stride};
    double lean=24*stride-15*brake+6*turn;
    P sh=hip+P{lean,-35-3*brake},face=sh+P{lean*.61,-20};
    double step=sin(phase),lift=cos(phase);
    for(int i:{-1,1}){
        double u=step*i;
        double recover=max(0.,lift*i);
        P foot=floor+blend({54*u-28*recover, -34*recover-25*u*u},{23+23.*i,0},brake);
        P knee=hinge(hip,foot,37,-.98);
        leg(hip,knee,foot,(.22-1.07*u+recover)*stride-.42*brake);
        P e=sh+blend({-7-32*u,24-14*u*u},{29.,4.+i*8},brake);
        P hand=e+blend({17-14*u,22*u-5},{17.,i*17.},brake);
        arm(sh,e,hand,u<-.55||brake>.55);
    }
    body(hip,sh,face);
    head(face,1-2*turn,-.27+.11*lift*stride+.46*turn,-10*stride+5*sin(phase)*brake,
        r<2.25?1:-1,(r>2.25&&r<2.45)?1:0,r<2.28?.64:r<2.81?0:1);
    for(int i=0;i<8;i++){
        double dt=r-i*.267;
        dust({398+i*39.6-12,494-i*23.2+98*(1-ease(i*.267,0,.60))},dt,-1);
    }
    dust({704,320},r-2.10,1);
}

void climb(double r){
    // Приседание, толчок, захват, срыв ноги и короткая подтяжка.
    P hip=key(r,{{0,{696,314}},{.45,{673,313}},{.74,{662,333}},
        {1.1,{646,254}},{1.35,{633,215}},{1.75,{627,221}},{2.25,{637,229}},
        {2.61,{647,215}},{2.98,{625,201}},{3.38,{620,230}},{3.72,{626,220}},
        {4.16,{626,191}},{4.46,{610,160}},{4.84,{579,118}},{5.08,{554,106}},{5.2,{547,125}}});
    double launch=ease(r,.7,1.34),top=ease(r,4.42,5.08);
    P sh=hip+key(r,{{0,{-7,-40}},{.72,{-23,-29}},{1.35,{-13,-40}},
        {2.31,{-21,-38}},{2.95,{-14,-36}},{3.4,{-7,-42}},
        {4.24,{-22,-31}},{4.68,{-36,-16}},{5.08,{5,-40}}});
    P face=sh+P{-6+12*top+14*launch*(1-top),-22};
    P hook={565,141};
    double slip=ease(r,3.04,3.34)-ease(r,3.88,4.26);
    for(int i:{-1,1}){
        P heel;
        if(i<0)heel=key(r,{{0,{676,384}},{.76,{636,384}},{1.26,{615,272}},{1.62,{572,234}},
            {2.24,{572,234}},{2.61,{576,206}},{3.05,{576,206}},{3.4,{579,260}},{3.82,{573,244}},
            {4.2,{573,218}},{4.56,{573,218}},{4.95,{591,155}},{5.2,{600,147}}});
        else heel=key(r,{{0,{716,384}},{.76,{694,384}},{1.37,{673,276}},{1.8,{659,276}},
            {2.31,{616,301}},{2.74,{635,287}},{3.35,{625,295}},{3.78,{644,271}},
            {4.26,{659,236}},{4.77,{656,157}},{5.2,{620,123}}});
        P knee=hinge(hip,heel,36,i<0?.94:-.77);
        knee=blend(knee,(hip+heel)*.5+P{4,-26},top);
        double toe=i<0?-3.14+.88*launch:3.14-.78*launch;
        leg(hip,knee,heel,toe*(1-top)-.63*top);
        P grip=hook+P{i*5.,i*3.};
        double reach=ease(r,.83+i*.075,1.31+i*.075);
        P hand=blend(sh+P{22.+i*28.,35.-i*12.},grip,reach);
        hand=blend(hand,hip+P{i*28.,-23},ease(r,4.83,5.18));
        P elbow=hinge(sh,hand,33,i<0?-.75:.76);
        arm(sh,elbow,hand,reach<.95||top>.8);
        if(reach>=.95&&top<.8){
            for(int j=-1;j<3;j++)line(hand+P{j*2.7,-1},hand+P{j*3.1-2,-7},2.1);
        }
    }
    body(hip,sh,face);
    head(face,-.91+top,.36-.38*slip-.24*top,4*launch*sin(7*r),-1,
        (r>.59&&r<.79)||(r>3.32&&r<3.51)?1:0,slip>.3||r<1.38?0:.65);
    dust({682,384},r-.8,1);
    dust({581,214},r-3.18,1);
}
void rest(double r){
    double sit=ease(r,0,.28),relax=ease(r,.45,1.33);
    double kick=ease(r,1.09,1.42),fall=ease(r,1.42,1.79);
    double rock=sin((r-1.42)*pi*3.78)*fall*exp(-max(0.,r-1.65)*1.3);
    P hip={575,128+19*sit-3*sin(sit*pi)};
    P sh=hip+P{4-30*relax,-42+10*relax+1.6*sin(r*6)};
    P face=sh+P{-4*relax,-23};
    // Руки сначала гасят приземление, потом складываются за головой.
    for(int i:{-1,1}){
        double u=ease(r,.31+.085*i,1.08+.085*i);
        P el=blend(hip+P{i*24.,-12},face+P{i*46.,2.-i*7.},u);
        P h=blend(hip+P{i*34.,5},face+P{i*12.,-7},u);
        h.y-=35*sin(u*pi);
        arm(sh,el,h,u<.7);
    }
    P knee1=hip+P{35,-26-17*sit};
    P heel1=hip+P{56,-1};
    P knee2=hip+P{44+7*kick,-17-4*sit-22*kick+12*fall};
    P heel2=hip+P{78+14*kick+6*rock,12-58*kick+42*fall+8*rock};
    leg(hip,knee1,heel1,-.28);
    leg(hip,knee2,heel2,-1.03-.36*kick+.48*fall+.29*rock);
    body(hip,sh,face);
    head(face,.35*(1-relax),-.1-.26*relax,3*sin(r*8)*(1-relax),1,
        (r>.17&&r<.31)||r>1.3?1:0,.43+.57*relax);
}

// У каждой фазы свой план и своя точка опоры. При изменении длительности
// растягиваем действие целиком, сохраняя моменты захвата и срыва.
int main(int argc, char **argv) try {
    if (argc != 5 && argc != 8)
        throw runtime_error("Вызов: actor run|climb|rest КАДРЫ 720|2160 КАТАЛОГ [DX DY МАСШТАБ]");
    string action = argv[1];
    int count = stoi(argv[2]), height = stoi(argv[3]);
    fs::path directory = argv[4];
    double dx = argc == 8 ? stod(argv[5]) : 0, dy = argc == 8 ? stod(argv[6]) : 0;
    double zoom = argc == 8 ? stod(argv[7]) : 1;
    if (count < 1 || (height != 720 && height != 2160) || !(zoom > 0) ||
        !isfinite(zoom) || !isfinite(dx) || !isfinite(dy))
        throw runtime_error("Проверьте длину, высоту кадра и масштаб");
    void (*draw)(double);
    double seconds;
    if (action == "run") { draw = runAlong; seconds = 3.27; }
    else if (action == "climb") { draw = climb; seconds = 5.2; }
    else if (action == "rest") { draw = rest; seconds = 3.24; }
    else throw runtime_error("Выберите run, climb или rest");
    if (!fs::create_directories(directory))
        throw runtime_error("Нужен новый каталог для слоя");
    fs::path previous;
    for (int i = 0; i < count; ++i) {
        auto file = directory / (to_string(i) + ".png");
        // Смена рисунка через кадр при 25 кадрах/с. На носителе без
        // жёстких ссылок сохраняем обычную копию повторной позы.
        if (i % 2) {
            error_code ec;
            fs::create_hard_link(previous, file, ec);
            if (ec) fs::copy_file(previous, file);
            continue;
        }
        auto image = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, height*16/9, height);
        c = cairo_create(image);
        cairo_scale(c, height/450., height/450.);
        cairo_translate(c, dx, dy);
        cairo_scale(c, zoom, zoom);
        draw(seconds * i / count);
        auto status = cairo_status(c);
        cairo_destroy(c);
        if (status == CAIRO_STATUS_SUCCESS)
            status = cairo_surface_write_to_png(image, file.c_str());
        cairo_surface_destroy(image);
        if (status != CAIRO_STATUS_SUCCESS) throw runtime_error(cairo_status_to_string(status));
        previous = file;
    }
    return 0;
} catch (const exception &e) {
    cerr << "Ошибка слоя — " << e.what() << endl;
    return 1;
}
