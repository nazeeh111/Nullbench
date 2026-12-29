// Independent integer-grid audit. Direct star-mesh elimination, no forest
// coefficients, interval arithmetic, optimization shortcuts or Python solver.
#include <iostream>
#include <string>
#include <vector>
#include <complex>
#include <map>
#include <cmath>
#include <stdexcept>
#include <algorithm>

using Z=std::complex<double>;
struct Part { char kind; int a,b; double value; };
struct Band {int lo,hi; double low,high;};
constexpr int N=12;

double transfer(const std::vector<Part>& parts,int n,int hz) {
    Z y[N][N]{};
    double w=2*std::acos(-1.0)*hz;
    for (auto p:parts) {
        Z g;
        if(p.kind=='C') g=Z(0,w*p.value);
        else if(p.kind=='L') g=Z(0,-1.0/(w*p.value));
        else if(p.kind=='R') g=Z(1.0/p.value,0);
        else throw std::runtime_error("unknown primitive");
        y[p.a][p.b]+=g;
        y[p.b][p.a]+=g;
    }
    for(int k=n-1;k>=3;k--) {
        Z sum=0;
        for(int i=0;i<k;i++)sum+=y[k][i];
        if(std::abs(sum)==0)throw std::runtime_error("star singular");
        for(int i=0;i<k;i++){
            Z f=y[i][k]/sum;
            for(int j=0;j<i;j++){
                y[i][j]+=f*y[k][j];
                y[j][i]=y[i][j];
            }
        }
    }
    double g=std::abs(y[2][1]/(y[2][0]+y[2][1]));
    if(!std::isfinite(g)) throw std::runtime_error("singular response");
    return g;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::string id;
    while (std::cin>>id) {
        int np,nb,nr;
        std::cin>>np>>nb>>nr;
        if(np<1||np>18||nb<1||nb>12||nr<1||nr>4) return 2;
        std::vector<Part> parts;
        std::map<std::string,int> ids={{"0",0},{"in",1},{"out",2}};
        auto index=[&](const std::string &s){
            if(!ids.count(s)){
                int next=static_cast<int>(ids.size());
                if(next>=N) throw std::runtime_error("too many nodes");
                ids[s]=next;
            }
            return ids.at(s);
        };
        for(int i=0;i<np;i++){
            std::string name,u,v;
            double value;
            std::cin>>name>>u>>v>>value;
            if(!std::cin||name.empty()||!(value>0))return 3;
            parts.push_back({name.at(0),index(u),index(v),value});
        }
        std::vector<Band> bands(nb);
        std::vector<double> guards(nr);
        for(auto& b:bands) std::cin>>b.lo>>b.hi>>b.low>>b.high;
        for(auto& g:guards) std::cin>>g;
        if(!std::cin) return 4;
        for(auto b:bands) {
            if(b.lo<100||b.hi>100000||b.hi<b.lo) return 5;
            std::vector<int> from(nr,b.lo);
            std::vector<char> prev(nr,'-');
            auto emit=[&](int r,int end) {
                std::cout<<id<<" "<<r<<" "<<from[r]<<" "<<end<<" "<<prev[r]<<"\n";
            };
            for(int hz=b.lo;hz<=b.hi;hz++) {
                double g=transfer(parts,static_cast<int>(ids.size()),hz);
                for(int r=0;r<nr;r++) {
                    double l=std::max(0.,g-guards[r]),u=g+guards[r];
                    char c=(u<b.low||l>b.high)?'F':(l>=b.low&&u<=b.high)?'P':'U';
                    if(hz!=b.lo&&prev[r]!=c){emit(r,hz-1);from[r]=hz;}
                    prev[r]=c;
                }
            }
            for(int r=0;r<nr;r++)emit(r,b.hi);
        }
    }
    return std::cin.eof()?0:6;
}
