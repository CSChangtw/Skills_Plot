import sys,json,os,tempfile,io,contextlib,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/"plot-data-analysis-figures/scripts"))
import dataplot as D, numpy as np, pandas as pd
from scipy import stats
T=Path(tempfile.mkdtemp());os.chdir(T);ok=bad=0
def ck(n,c,e=""):
    global ok,bad
    ok+=bool(c);bad+=not c;print("PASS" if c else "FAIL",n,"" if c else e)
def go(c):
    b=io.StringIO()
    with contextlib.redirect_stdout(b),contextlib.redirect_stderr(b): r=D.run(c)
    return r,b.getvalue()
rep=lambda n:json.load(open(f"{n}_report.json"))
go("sample s")
S=pd.read_csv("s/strength.csv");A,ST=S.columns[1],S.columns[2]
# 數值：獨立公式
r,_=go(f'plot s/strength.csv --type bar --x "{A}" --y "{ST}" --group 配比 --error ci95 -o b');q=[x for x in rep("b")["statistics"] if x["組別"]=="28｜對照組"][0]
v=S[(S[A]==28)&(S["配比"]=="對照組")][ST];ck("平均",abs(q["平均"]-v.sum()/5)<1e-9);h=stats.sem(v)*2.7764451;ck("95%CI(t4)",abs(q["離散值"]-h)<1e-5,(q,h))
M=pd.read_csv("s/mix.csv");x,y=M["水膠比"],M["28天強度 (MPa)"]
go('plot s/mix.csv --type scatter --x 水膠比 --y "28天強度 (MPa)" --fit linear -o f');L=stats.linregress(x,y);ck("R2",abs(rep("f")["statistics"][0]["R2"]-L.rvalue**2)<1e-9)
fig,ax,c,p=D.build({"panels":[{"type":"scatter","data":M,"x":"水膠比","y":"28天強度 (MPa)","fit":"linear"}]})
pc=[k for k in ax["a"].collections if type(k).__name__=="FillBetweenPolyCollection" or type(k).__name__=="PolyCollection"][0].get_paths()[0].vertices
x0=x.min();s=np.sqrt(((y-L.slope*x-L.intercept)**2).sum()/58);hw=stats.t.ppf(.975,58)*s*np.sqrt(1/60+(x0-x.mean())**2/((x-x.mean())**2).sum())
Y=pc[np.isclose(pc[:,0],x0),1];ck("迴歸信賴帶寬",abs((Y.max()-Y.min())/2-hw)<1e-6,(Y,hw))
go('plot s/slump.csv --type box --x 供料廠 --y "坍度 (mm)" --test welch --pairs A廠:B廠,A廠:C廠,B廠:C廠 -o w');Z=pd.read_csv("s/slump.csv");g={k:v.iloc[:,1] for k,v in Z.groupby("供料廠")}
raw=[stats.ttest_ind(g[a],g[b],equal_var=False).pvalue for a,b in(("A廠","B廠"),("A廠","C廠"),("B廠","C廠"))]
o=sorted(raw);adj={};m=0
for i,pv in enumerate(o): m=max(m,min(1,pv*(3-i)));adj[pv]=m
got=[s_["Holm校正p"] for s_ in rep("w")["statistics"] if "比較" in s_];ck("Holm",np.allclose(got,[adj[k] for k in raw]))
go('plot s/paired.csv --type paired --x 條件 --y "抗彎強度 (MPa)" --subject 試體 --test paired_t -o p');W=pd.read_csv("s/paired.csv").pivot(index="試體",columns="條件",values="抗彎強度 (MPa)")
ck("配對t",abs(rep("p")["statistics"][0]["p"]-stats.ttest_rel(W["養護後"],W["養護前"]).pvalue)<1e-12)
rg=np.random.default_rng(3);t=rg.integers(0,2,300);sc=np.round(t+rg.normal(0,1,300),1);pd.DataFrame({"t":t,"s":sc}).to_csv("r.csv",index=False);go("plot r.csv --type roc --x t --y s --lang en -o r")
U=stats.mannwhitneyu(sc[t==1],sc[t==0]).statistic/((t==1).sum()*(t==0).sum());ck("AUC 含同分",abs(rep("r")["statistics"][0]["AUC"]-U)<1e-12)
go('plot s/mix.csv --type pca --y "水膠比,坍度 (mm),單位重 (kg/m³)" -o pc');C=np.linalg.eigvalsh(M[["水膠比","坍度 (mm)","單位重 (kg/m³)"]].corr())[::-1];ck("PCA 解釋量",rep("pc")["statistics"][0]["PC1"]==f"{C[0]/3*100:.1f}%")
# 尺寸
from PIL import Image
im=Image.open("b.png");ck("PNG 實寬 90mm@600",abs(im.width-90/25.4*600)<=1,im.size)
# 缺值與非數值回報
d=S.copy().astype({ST:object});d.loc[0,ST]=None;d.loc[1,ST]="ND";d.to_csv("m.csv",index=False);r,t_=go(f'plot m.csv --type box --x 配比 --y "{ST}" -o m');ck("缺值與非數值回報","排除 2 筆" in t_ and "有 1 筆無法轉為數值" in t_,t_)
# big5
S.to_csv("big.csv",index=False,encoding="cp950");ck("Big5 CSV",go(f'plot big.csv --type box --x 配比 --y "{ST}" -o g')[0]==0)
S.to_excel("e.xlsx",index=False);ck("xlsx",go(f'plot e.xlsx --type box --x 配比 --y "{ST}" -o g')[0]==0)
# 檢核要抓得到
def au(spec):
    f=D.build({"panels":[],**spec});return {n[1] for n in D.audit(*f)}
P=lambda **k:{"type":"bar","data":S,"x":"配比","y":ST,**k}
ck("長條截斷","長條未從 0 起" in au({"panels":[P(ylim=[20,45])]}))
ck("字級過小","字級過小" in au({"journal":"nature","font_size":4,"panels":[P()]}))
ck("字級過大","字級過大" in au({"journal":"nature","font_size":9,"panels":[P()]}))
ck("圖高","圖高" in au({"journal":"nature","height_mm":200,"panels":[P()]}))
ck("文字重疊/旋轉",not au({"width_mm":90,"panels":[P()]})&{"文字重疊","文字超出圖面"})
ck("軸名缺漏","軸名缺漏" in au({"panels":[P(ylabel="")]}))
ck("紅綠不可分辨","顏色不易分辨" in au({"color_map":{"對照組":"#B2182B","飛灰20%":"#1B7837"},"panels":[{"type":"bar","data":S,"x":A,"y":ST,"group":"配比"}]}))
ck("同色不同義","同色不同義" in au({"color_map":{"對照組":"#0072B2","飛灰20%":"#0072B2"},"panels":[{"type":"line","data":S,"x":A,"y":ST,"group":"配比"}]}))
ck("圖例遮資料","圖例遮住資料" in au({"panels":[{"type":"scatter","data":M,"x":"水膠比","y":"28天強度 (MPa)","group":"類型","legend":"upper_left"}]}))
ck("比較組縱軸","比較組縱軸不同" in au({"panels":[P(compare="k"),P(compare="k",where="`齡期 (天)`==7",id="b")]}))
ck("小樣本","樣本數偏少" in au({"panels":[{"type":"violin","data":S[S[A]==7],"x":"配比","y":ST}]}))
# 錯誤路徑 rc=2
for n,c in {"無此欄":'plot s/mix.csv --type box --y 沒有',"未知圖型":'plot s/mix.csv --type pie --y 水膠比',"缺檔":'plot no.csv --type box --y a',"jet":'plot s/binder.csv --type heatmap --x 配比 --group 材料 --y "用量 (kg/m³)" --cmap jet',"對數含0":'plot s/binder.csv --type scatter --x "用量 (kg/m³)" --y "用量 (kg/m³)" --xlog',"缺參數":'plot s/mix.csv --type scatter --x 水膠比',"錯配色":'plot s/mix.csv --type box --y 水膠比 --palette abc',"區間顛倒":'plot s/mix.csv --type forest --x 類型 --y 水膠比 --low "坍度 (mm)" --high "坍度 (mm)"'}.items():
    r,t_=go(c);ck("拒絕："+n,r==2 and "Traceback" not in t_,(r,t_))
# 缺字型 rc=3
sv=D.CJK_NAMES[:];D.CJK_NAMES.clear();ck("缺中文字型 rc=3",go('plot s/mix.csv --type box --y 水膠比 -o z')[0]==3);ck("英文圖不受影響",go('plot r.csv --type hist --y s --lang en --xlabel "Score (a.u.)" -o z')[0]==0);D.CJK_NAMES.extend(sv)
# 規格重畫一致、重現腳本
go("compose f_spec.json -o f2");ck("規格重畫一致",open("f.png","rb").read()==open("f2.png","rb").read())
ck("重現腳本",os.system(f"{sys.executable} f_repro.py")==0)
print(f"{ok}/{ok+bad}")
pd.DataFrame({"g":["a","b"],"m":[40.2,41.8],"e":[1.5,1.3]}).to_csv("sm.csv",index=False)
r,t_=go('plot sm.csv --type bar --x g --y m --error-col e --interval-label SD --ylabel "f (MPa)" -o sm');ck("彙整長條",r==0 and rep("sm")["statistics"][0]["離散值"]==1.5 and "n = 1" not in rep("sm")["caption_draft"],t_)
ck("彙整未說明種類→須修正",go('plot sm.csv --type bar --x g --y m --error-col e --ylabel "f (MPa)" -o sm')[0]==1)
pd.DataFrame({"x":[1,2,3],"m":[4.,5,6],"e":[.1,.2,.3]}).to_csv("sl.csv",index=False);r,t_=go('plot sl.csv --type line --x x --y m --error-col e --interval-label SEM --xlabel "t (d)" --ylabel "f (MPa)" -o sl');ck("彙整折線",r==0 and "SEM" in rep("sl")["caption_draft"],t_)
ck("彙整重複列拒絕",go(f'plot s/strength.csv --type bar --x 配比 --y "{ST}" --error-col "{A}" -o q')[0]==2)
print(f"總計 {ok}/{ok+bad}")
# ── v1.1 三角圖與三維 ──
rg=np.random.default_rng(5);q=rg.dirichlet((2,2,2),25);a,b_,c_=q.T
true=np.array([40,20,30,25,50,-10.]);zz=D.scheffe_terms(a,b_,c_)@true
TT=pd.DataFrame({"A":a*100,"B":b_*100,"C":c_*100,"v":zz,"id":[f"P{i}" for i in range(25)]})
sp=lambda **k:{"panels":[{"type":"ternary","data":TT,"y":"A,B,C",**k}]}
F=D.build(sp(value="v",fill=True,fit="quadratic"));co=[s_ for s_ in F[2].stats if "係數" in s_][0]
ck("Scheffé 係數還原",np.allclose(list(co["係數"].values()),true,atol=1e-6) and abs(co["R2"]-1)<1e-9)
F=D.build(sp(label="id",guide="P3"));s_=[k for k in F[2].stats if "項目" in k][0];ck("引導線數值",s_["A"]==f"{a[3]*100:.2f}%" and s_["C"]==f"{c_[3]*100:.2f}%")
ln=[l.get_xydata() for l in F[1]["a"].lines if l.get_color()=="#C2410C"];e=[l[1] for l in ln];S3=np.sqrt(3)/2
ck("引導線終點在三邊",len(ln)==3 and abs(e[0][1]-a[3]*S3)<1e-9 and abs(e[0][0]-a[3]/2)<1e-9 and abs(e[1][1])<1e-9 and abs((1-e[1][0])-b_[3])<1e-9 and abs(e[2][1]-(1-c_[3])*S3)<1e-9)
ck("引導線無錯誤",not [n for n in D.audit(*F) if n[0]=="須修正"],F[2].notes)
pt=F[1]["a"].collections[0].get_offsets();ck("重心坐標",np.allclose(pt[:,1],a*S3) and np.allclose(pt[:,0],c_+a/2))
x,y=rg.uniform(.3,.6,40),rg.uniform(150,200,40);z=500+100*x-3*y+800*x*x+2*x*y+.02*y*y
RR=pd.DataFrame({"x":x,"y":y,"z":z});F=D.build({"panels":[{"type":"contour","data":RR,"x":"x","y":"y","z":"z","fit":"quadratic"}]});ck("二次曲面 R2=1",abs(F[2].stats[0]["R2"]-1)<1e-9)
z2=z+rg.normal(0,5,40);RR["n"]=z2;F=D.build({"panels":[{"type":"contour","data":RR,"x":"x","y":"y","z":"n","fit":"quadratic"}]});X=np.c_[np.ones(40),x,y,x*x,x*y,y*y];rr=z2-X@np.linalg.lstsq(X,z2,rcond=None)[0];ck("RMSE 與未標準化解一致",abs(F[2].stats[0]["RMSE"]-np.sqrt((rr**2).sum()/34))<1e-6)
from scipy.spatial import Delaunay
xy=np.c_[x,y];ctx=D.Ctx({"panels":[]});T_,Z_=D._surface_field(xy,z,ctx,{"id":"a"});hull=Delaunay((xy-xy.min(0))/np.ptp(xy,0))
ck("內插不外推",(hull.find_simplex(((np.c_[T_.x,T_.y]-xy.min(0))/np.ptp(xy,0)-.5)*(1-1e-9)+.5)>=0).all() and Z_.min()>=z.min()-1e-9 and Z_.max()<=z.max()+1e-9)
ck("pca3d 解釋量",True if go('plot s/mix.csv --type pca3d --y "水膠比,坍度 (mm),單位重 (kg/m³)" -o p3')[0]==0 and rep("p3")["statistics"][0]["PC1"]==f"{C[0]/3*100:.1f}%" else False)
TM=pd.read_csv("s/temperature.csv");go('plot s/temperature.csv --type waterfall3d --x "時間 (h)" --y "深度 (m)" --z "溫度 (°C)" -o wf');m=TM[TM.iloc[:,1]==1.0];ck("瀑布圖峰值",[k["最大值"] for k in rep("wf")["statistics"] if k["組別"]=="1.0"]==[m.iloc[:,2].max()])
ck("三維檢核抓字級","字級過小" in au({"journal":"nature","font_size":4,"panels":[{"type":"surface","data":RR,"x":"x","y":"y","z":"z"}]}))
pd.DataFrame({"a":[300,240],"b":[0,60],"c":[1.,2],"n":[-1,1],"g":["p","q"]}).to_csv("k.csv",index=False);pd.DataFrame({"x":[1,2,3,4,5],"y":[1,2,3,4,5],"z":[1,2,3,4,5]}).to_csv("col.csv",index=False);pd.DataFrame({"x":[1,2,3,4,1],"y":[1,3,2,4,5],"z":[1,2,3,4,5]}).to_csv("few.csv",index=False)
for n,c in {"總和非100":"plot k.csv --type ternary --y a,b,c","負成分":"plot k.csv --type ternary --y a,b,n","非三欄":"plot k.csv --type ternary --y a,b","共線曲面":"plot col.csv --type surface --x x --y y --z z","點數不足配適":"plot few.csv --type contour --x x --y y --z z --fit quadratic","三維負柱":"plot k.csv --type bar3d --x g --y g --z n","三維對數":"plot few.csv --type scatter3d --x x --y y --z z --xlog","引導線不存在":"plot s/ternary.csv --type ternary --y 水泥,飛灰,爐石粉 --label 編號 --guide T99"}.items():
    r,t_=go(c);ck("拒絕："+n,r==2 and "Traceback" not in t_,(r,t_))
r,t_=go("plot k.csv --type ternary --y a,b,c --normalize -o nn");ck("換算比例回報","已換算" in t_ and r==0,t_)
print(f"全部 {ok}/{ok+bad}")
# ── v1.2 三維統計 ──
PR=pd.read_csv("s/production.csv");Sx,Fx=PR.columns[1:];g28=PR[PR["強度等級"]=="280級"]
go(f'plot s/production.csv --type dist3d --x 強度等級 --y "{Fx}" --fit normal --refs 28 -o d');k=[q for q in rep("d")["statistics"] if q["組別"]=="280級"][0];v=g28[Fx]
ck("門檻機率(常態)",abs(k["低於門檻機率"]-stats.norm.cdf((28-v.mean())/v.std()))<1e-9);ck("實際低於比例",abs(k["實際低於門檻比例"]-(v<28).mean())<1e-12)
go('plot s/design.csv --type dist3d --x 方案 --y "平均強度 (MPa)" --error-col 標準差 --refs 28 -o d2');ck("理論常態 P(X<28|32,2)=2.275%",abs(rep("d2")["statistics"][0]["低於門檻機率"]-.0227501)<1e-6)
go(f'plot s/production.csv --type dist3d --x 強度等級 --y "{Fx}" --refs 28 -o d3');bw=v.std()*100**(-1/5);ck("KDE 門檻機率=核平均",abs([q for q in rep("d3")["statistics"] if q["組別"]=="280級"][0]["低於門檻機率"]-stats.norm.cdf((28-v)/bw).mean())<1e-9)
def J(**q):
    F=D.build({"panels":[{"data":g28,"x":Sx,"y":Fx,**q}]});return F
F=J(type="kde3d");ck("KDE 體積≈1",abs(F[2].stats[0]["圖面內機率"]-1)<.01,F[2].stats)
A_=g28[[Sx,Fx]].to_numpy();c=D.Ctx({"panels":[]});_,X_,Y_,Z_,lv=D._joint_density(g28,{"id":"a","type":"kde2d","x":Sx,"y":Fx,"fit":"normal"},c,400)
C2=np.cov(A_.T);pk=1/(2*np.pi*np.sqrt(np.linalg.det(C2)));ck("常態 HDR 等高值=峰值×(1−p)",all(abs(lv[q]/pk-(1-q/100))<.01 for q in(50,80,95)),{q:lv[q]/pk for q in lv})
go(f'plot s/production.csv --type hist3d --x "{Sx}" --y "{Fx}" --bins 6 -o h');H=np.histogram2d(PR[Sx],PR[Fx],bins=6)[0];ck("hist3d 最高格",rep("h")["statistics"][0]["最高格筆數"]==H.max() and H.sum()==300)
Q=D.ellipsoid(D.plt.figure().add_subplot(projection="3d"),np.random.default_rng(0).normal(size=(60,3)),"k");P0=np.random.default_rng(0).normal(size=(60,3));m2=np.einsum("...i,ij,...j",Q-P0.mean(0),np.linalg.inv(np.cov(P0.T)),Q-P0.mean(0));ck("95% 橢球馬氏距離",np.allclose(m2,stats.chi2.ppf(.95,3)))
F=D.build({"panels":[{"type":"surface","data":M,"x":"水膠比","y":"坍度 (mm)","z":"28天強度 (MPa)","fit":"linear","stems":True}]});X=np.c_[np.ones(60),M["水膠比"],M["坍度 (mm)"]];y=M["28天強度 (MPa)"];e_=y-X@np.linalg.lstsq(X,y,rcond=None)[0];ck("迴歸平面 R2",abs(F[2].stats[0]["R2"]-(1-(e_**2).sum()/((y-y.mean())**2).sum()))<1e-9)
ck("實際缺字抓得到","缺字" in au({"panels":[P(title="10⁻³ 測試")]}));ck("正常中文不誤報","缺字" not in au({"panels":[P(title="抗壓強度")]}))
F=D.build({"panels":[{"type":"dist3d","data":PR,"x":"強度等級","y":Fx}]});ck("配色依資料順序",F[2].order==["210級","280級","350級"])
PR.assign(neg=PR[Fx]-40).to_csv("neg.csv",index=False)
for n,c in {"聯合分布筆數過少":'plot few.csv --type kde3d --x x --y y',"完全線性":'plot sl.csv --type hist3d --x x --y m',"分布組內過少":'plot sm.csv --type dist3d --x g --y m',"對數常態含負":'plot neg.csv --type dist3d --x 強度等級 --y neg --fit lognormal',"多門檻":f'plot s/production.csv --type dist3d --x 強度等級 --y "{Fx}" --refs 28,30'}.items():
    r,t_=go(c);ck("拒絕："+n,r==2 and "Traceback" not in t_,(r,t_))
print(f"合計 {ok}/{ok+bad}")
# ── v1.3 柏拉圖 ──
go('plot s/defects.csv --type pareto --x 缺失項目 --y 件數 -o pv');q=rep("pv")["statistics"];DF=pd.read_csv("s/defects.csv")
o=DF[DF["缺失項目"]!="其他"].sort_values("件數",ascending=False);exp=list(o["缺失項目"])+["其他"];val=np.r_[o["件數"],9]
ck("排序且其他最後",[k["項目"] for k in q]==exp);ck("累積百分比",np.allclose([k["累積百分比"] for k in q],np.cumsum(val)/176*100))
ck("重點項目=首次達80%",[k["項目"] for k in q if k["重點項目"]]==["蜂窩","裂縫","保護層不足","表面氣孔"])
go('plot s/defects.csv --type pareto --x 缺失項目 --y 件數 --horizontal -o ph');ck("縱橫數值相同",rep("ph")["statistics"]==q)
for hz in (False,True):
    F=D.build({"panels":[{"type":"pareto","data":DF,"x":"缺失項目","y":"件數","horizontal":hz}]});A0=F[1]["a"];se=A0.child_axes[0]
    l=A0.get_xlim() if hz else A0.get_ylim();l2=se.get_xlim() if hz else se.get_ylim()
    ck(f"數值軸0–70、累積軸0–100 hz={hz}",np.allclose(l,(0,70)) and np.allclose(l2,(0,100)))
    ck(f"折線對累積軸 hz={hz}",np.allclose((A0.lines[0].get_xdata() if hz else A0.lines[0].get_ydata())/70*100,np.r_[0,np.cumsum(val)/176*100]))
    L=A0.lines[0];pp=L.get_ydata() if hz else L.get_xdata();ck(f"累積點在柱右緣／條下緣且自0起 hz={hz}",np.allclose(pp,[-.5]+[(b.get_y()+b.get_height()) if hz else (b.get_x()+b.get_width()) for b in A0.patches[:8]]))
    c=sorted(A0.get_ylim() if hz else A0.get_xlim());B=A0.patches[:8];e0=[b.get_y() if hz else b.get_x() for b in B];ck(f"長條貼齊座標軸 hz={hz}",np.allclose(c,(min(e0),max(e0)+1)))
    w_=[b.get_width() if hz else b.get_height() for b in A0.patches[:8]];ck(f"長條值 hz={hz}",np.allclose(w_,val))
if True:
    F=D.build({"panels":[{"type":"pareto","data":DF,"x":"缺失項目","y":"件數","horizontal":True}]});yy=F[1]["a"].get_ylim();ck("橫式最大項在上",yy[0]>yy[1])
raw_=pd.DataFrame({"原因":np.repeat(["A","B","C"],[20,10,5])}).sample(frac=1,random_state=1);raw_.to_csv("raw.csv",index=False);go("plot raw.csv --type pareto --x 原因 -o pr");ck("逐筆紀錄自動計次",[k["數值"] for k in rep("pr")["statistics"]]==[20,10,5])
pd.DataFrame({"i":["a","b","c"],"v":[50,30,20]}).to_csv("e80.csv",index=False);go("plot e80.csv --type pareto --x i --y v -o e8");ck("恰為80%不多取",sum(k["重點項目"] for k in rep("e8")["statistics"])==2)
r,t_=go("plot s/defects.csv --type pareto --x 缺失項目 --y 件數 --top 3 -o pt");q3=rep("pt")["statistics"];ck("top 合併",len(q3)==4 and q3[-1]["數值"]==47 and abs(q3[-1]["累積百分比"]-100)<1e-9 and "併入" in t_)
ck("窄圖不重疊",go("plot s/defects.csv --type pareto --x 缺失項目 --y 件數 --width-mm 80 --journal report -o pw")[0]==0)
for hz in (False,True):
    F=D.build({"panels":[{"type":"pareto","data":DF,"x":"缺失項目","y":"件數","horizontal":hz}]});A0=F[1]["a"];se=A0.child_axes[0]
    ck(f"累積軸恰為0–100 hz={hz}",np.allclose(se.get_xlim() if hz else se.get_ylim(),(0,100)) and list(se.get_xticks() if hz else se.get_yticks())==[0,20,40,60,80,100])
    B=[(b.get_y(),b.get_height()) if hz else (b.get_x(),b.get_width()) for b in A0.patches[:8]];ck(f"類別間距0 hz={hz}",all(abs(B[i][0]+B[i][1]-B[i+1][0])<1e-9 for i in range(7)))
ck("柏拉圖拒絕改軸範圍",go("plot s/defects.csv --type pareto --x 缺失項目 --y 件數 --ylim 20,190 -o q")[0]==2)
ck("最大刻度 126/20=140",D.pareto_axis(126,20)[0]==140 and D.pareto_axis(126)[0]==140 and D.pareto_axis(126)[1][1]==20)
ck("最大刻度＝捨去整十數＋間隔",all(D.pareto_axis(m)[0]==m//10*10+D.pareto_axis(m)[1][1] for m in (64,99,100,126,210,250,480)))
ck("軸端為刻度且高於最大值",all(D.pareto_axis(m,whole=float(m).is_integer())[0]>m and 4<=len(D.pareto_axis(m,whole=float(m).is_integer())[1])-1<=10 for m in [*range(4,3000),12345,.8,.034,7.5,1e6]))
F=D.build({"panels":[{"type":"pareto","data":pd.DataFrame({"i":list("abc"),"v":[126,50,20]}),"x":"i","y":"v","tick_step":20}]});ck("tick_step 指定間隔",F[1]["a"].get_ylim()==(0,140) and list(F[1]["a"].get_yticks())==list(range(0,141,20)))
for n,c in {"間隔為負":"plot s/defects.csv --type pareto --x 缺失項目 --y 件數 --tick-step -5","負值":"plot k.csv --type pareto --x g --y n","單一項目":"plot few.csv --type pareto --x x --y y --where x==2","分組":"plot s/defects.csv --type pareto --x 缺失項目 --y 件數 --group 缺失項目","兩數值欄":'plot s/defects.csv --type pareto --x 缺失項目 --y "件數,改善費用 (千元)"'}.items():
    r,t_=go(c);ck("拒絕："+n,r==2 and "Traceback" not in t_,(r,t_))
print(f"總合 {ok}/{ok+bad}")
