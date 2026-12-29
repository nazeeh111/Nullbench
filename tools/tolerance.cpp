// Numeric cross-check of branch tolerance intervals. Independent of symbolic
// networks and polynomial threshold tests. Input is the study's bounded menu.
#include <algorithm>
#include <array>
#include <cmath>
#include <complex>
#include <iostream>
#include <limits>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>
using Z=std::complex<double>;
using namespace std;
const double tau=2*acos(-1.);
struct Part{char type;int i,j;double value;};
struct Port{Z gain, impedance;};
struct Band{int lo,hi;double low,high;};
struct Variant{string key;bool bridge;double R,L,C;};
constexpr int cap=12;

Port solve(const vector<Part>& parts,int n,int hz){
    // Solve for unit terminal drive and for 1 A output injection in one pass.
    Z m[cap][cap+2]{};
    m[0][n+1]=1.;
    const double w=tau*hz;
    for(auto p:parts){
        if(p.type!='R'&&p.type!='C'&&p.type!='L')throw runtime_error("unknown part");
        Z y=p.type=='R'?Z(1./p.value,0):p.type=='L'?Z(0,-1./(p.value*w)):Z(0,w*p.value);
        auto stamp=[&](int a,int b){
            if(a<0)return;
            m[a][a]+=y;
            if(b>=0)m[a][b]-=y;
            if(b==-1)m[a][n]+=y;
        };
        stamp(p.i,p.j); stamp(p.j,p.i);
    }
    for(int k=0;k<n;++k){
        int pivot=k;
        for(int i=k+1;i<n;++i)if(norm(m[i][k])>norm(m[pivot][k]))pivot=i;
        if(pivot!=k)for(int j=k;j<n+2;++j)swap(m[pivot][j],m[k][j]);
        Z z=m[k][k];
        if(abs(z)==0.)throw runtime_error("singular grid");
        for(int j=k;j<n+2;++j)m[k][j]/=z;
        for(int i=0;i<n;++i)if(i!=k){
            Z s=m[i][k];
            for(int j=k;j<n+2;++j)m[i][j]-=s*m[k][j];
        }
    }
    return {m[0][n],m[0][n+1]};
}

struct Range{
    double lo=numeric_limits<double>::infinity(),hi=0;
    void include(double value){
        if(!isfinite(value)||value<0)throw runtime_error("invalid amplitude");
        lo=min(lo,value);
        hi=max(hi,value);
    }
    void finish(){lo=sqrt(lo);hi=sqrt(hi);}
};

struct Ranges{Range corners,all;};
double twice(Z a,Z b){return 2*(a.real()*b.real()+a.imag()*b.imag());}

Ranges span(Port p,Variant v,int hz){
    const double w=tau*hz;
    const Z m=p.gain,z=p.impedance,e=v.bridge?z:Z(0.);
    const double left=v.R*.95,right=v.R*1.05;
    const double low=w*v.L*.9-1/(w*v.C*.95),high=w*v.L*1.1-1/(w*v.C*1.05);
    // Over a rectangle the modulus of a fractional linear transfer attains
    // its extremes on the boundary, except for a possible zero inside.
    Range corners;
    for(double r:{left,right})for(double x:{low,high}){
        Z a(r,x);
        corners.include(norm(m*a+e)/norm(a+z));
    }
    Range all=corners;
    if(norm(m)>0){
        Z zero=-e/m;
        if(left<=zero.real()&&zero.real()<=right&&low<=zero.imag()&&zero.imag()<=high)
            all.include(0);
    }
    auto edge=[&](Z a,Z b){
        // a+b*t, 0<t<1. Differentiate the squared modulus of the ratio.
        const Z N=m*a+e,M=m*b,D=a+z;
        double u=norm(M),v=twice(N,M),k=norm(N),p0=norm(b),q=twice(D,b),c=norm(D);
        double A=u*q-p0*v,B=2*(u*c-k*p0),C=v*c-k*q;
        auto eval=[&](double t){
            if(t>0 && t<1)all.include(norm(N+M*t)/norm(D+b*t));
        };
        if(A==0){
            if(B!=0)eval(-C/B);
        }else if(B*B>=4*A*C){
            double r=-.5*(B+copysign(sqrt(B*B-4*A*C),B));
            if(r!=0){eval(r/A);eval(C/r);}
        }
    };
    edge({left,low},{right-left,0});edge({left,high},{right-left,0});
    edge({left,low},{0,high-low});edge({right,low},{0,high-low});
    all.finish();corners.finish();
    return {corners,all};
}

char grade(double control, Range g,Band band,double doubled){
    if(control+doubled>band.high||max(0.,control-doubled)<band.low)return '-';
    if(g.hi+doubled<band.low)return 'L';
    if(g.lo-doubled>band.high)return 'H';
    return '-';
}

int main(){
    ios::sync_with_stdio(false);
    int parts,bands,recipes,count,legacy;
    if(!(cin>>parts>>bands>>recipes>>count>>legacy) || parts<1||parts>15||bands<1||bands>12||
         recipes<1||recipes>4||count<0||count>1904||legacy<1||legacy>300) return 2;
    vector<Part> network;
    map<string,int> nodes={{"in",-1},{"0",-2},{"out",0}};
    auto index=[&](const string &name){
        if(!nodes.count(name)){
            int k=int(nodes.size())-2;
            if(k>=cap)throw runtime_error("oversized network");
            nodes[name]=k;
        }
        return nodes[name];
    };
    for(int i=0;i<parts;++i){
        string name,u,v;double value;
        if(!(cin>>name>>u>>v>>value)||value<=0)return 3;
        network.push_back({name.at(0),index(u),index(v),value});
    }
    vector<Band> mask(bands);
    vector<double> guards(recipes);
    vector<array<int,2>> original(legacy);
    for(auto& b:mask){
        if(!(cin>>b.lo>>b.hi>>b.low>>b.high)||b.lo<100||b.hi>100000||b.hi<b.lo)return 4;
    }
    for(auto& r:guards)if(!(cin>>r)||r<=0)return 5;
    for(auto& q:original)if(!(cin>>q[0]>>q[1])||q[1]<0||q[1]>=recipes)return 6;
    vector<Port> table(100002);
    for(auto b:mask)for(int h=b.lo-1;h<=b.hi+1;h++)
        table[h]=solve(network,(int)nodes.size()-2,h);
    for(int i=0;i<count;i++){
        Variant v;
        if(!(cin>>v.key>>v.bridge>>v.R>>v.L>>v.C)||min({v.R,v.L,v.C})<=0)return 7;
        bool prior=true;
        int old=0;
        long long interior=0;
        for(auto b:mask){
            vector<array<array<char,4>,2>> data(b.hi-b.lo+3);
            for(int h=b.lo-1;h<=b.hi+1;h++){
                const auto g=span(table[h],v,h);
                const double base=abs(table[h].gain);
                if(h>=b.lo && h<=b.hi && (g.corners.lo-g.all.lo>1e-9||g.all.hi-g.corners.hi>1e-9))interior++;
                auto& vrow=data[h-b.lo+1];
                for(int r=0;r<recipes;r++){
                    vrow[0][r]=grade(base,g.corners,b,2*guards[r]);
                    vrow[1][r]=grade(base,g.all,b,2*guards[r]);
                }
                for(auto q:original)if(q[0]>=b.lo&&q[0]<=b.hi&&abs(q[0]-h)<=1){
                    old++;
                    if(max(0.,min(base,g.all.lo)-2*guards[q[1]])<b.low||
                            max(base,g.all.hi)+2*guards[q[1]]>b.high)prior=false;
                }
            }
            for(int r=0;r<recipes;r++)for(int a=0;a<=1;a++){
                int from=b.lo+1;
                char last='-';
                for(int h=b.lo+1;h<=b.hi;h++){
                    int o=h-b.lo+1;
                    char hit=(h<b.hi && data[o-1][a][r]==data[o+1][a][r]&&
                             data[o][a][r]==data[o-1][a][r])?data[o][a][r]:'-';
                    if(hit!=last){
                        if(last!='-')cout<<v.key<<" "<<a<<" "<<r<<" "<<from<<" "<<h-1<<" "<<last<<"\n";
                        from=h;last=hit;
                    }
                }
            }
        }
        if(old!=3*legacy)return 8;
        cout<<v.key<<" end "<<prior<<" "<<interior<<"\n";
    }
}
