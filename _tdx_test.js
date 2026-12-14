// 提取 index.html 中的真实 TDX 引擎并跑通两类公式
const fs=require('fs');
const html=fs.readFileSync('index.html','utf8');
const start=html.indexOf('const TDX=(function(){');
const anchor=html.indexOf('return {run:run,paramsOf:paramsOf};');
const end=html.indexOf('})();',anchor);
const code=html.slice(start,end+5).replace('const TDX=','TDX=');
let TDX=null;
eval(code);

// 构造 120 根模拟 K 线（含 amount/capital）
function rnd(a,b){return a+Math.random()*(b-a);}
const N=120, kl=[];
let c=10;
for(let i=0;i<N;i++){
  const o=c; const hi=o*rnd(1,1.05), lo=o*rnd(0.95,1); const cl=rnd(lo,hi);
  const vol=Math.round(rnd(1e6,5e6));
  kl.push({date:20240101+i, open:o, high:hi, low:lo, close:cl, vol:vol, amount:vol*((hi+lo+cl)/3), capital:1e9});
  c=cl;
}

const cases=[
  // 1) 裸绘制 + 字符串字面量
  "STICKLINE(CLOSE>OPEN,0,1,1,0),COLORRED;DRAWICON(HIGH>REF(HIGH,1),HIGH,'SELL');DRAWTEXT(CLOSE>OPEN,CLOSE,'买');",
  // 2) FILTER / BETWEEN
  "X:=FILTER(CLOSE>MA(CLOSE,5),5);DRAWICON(X,LOW,'BUY');Y:=BETWEEN(CLOSE,MA(CLOSE,10),MA(CLOSE,20));Y:NUMTOP;",
  // 3) ZIG/PEAK/TROUGH/TROUGHBARS + 中间换行 + 双逗号空风格段
  "VAR7:=EMA(MAX(CLOSE-REF(CLOSE,1),0),34);\n操盘:MA(CLOSE,6);\nK:=EMA(VAR7,5)*2, , COLORFF00FF;\n底:TROUGH(2,5,1);\n顶:PEAK(1,5,1);\nDRAWICON(TROUGHBARS(2,5,1)<5,底,'BUY');",
  // 4) AMOUNT 接入 + RSV/KDJ 风格
  "RSV:=(CLOSE-LLV(LOW,9))/(HHV(HIGH,9)-LLV(LOW,9))*100;\nK:SMA(RSV,3,1);\nD:SMA(K,3,1);\nJ:3*K-2*D;\nVAR7:=EMA(AMOUNT/VOL/100,3);\nSTICKLINE(J>K,K,D,1,0),COLORRED;",
  // 5) 库内 USUB（点股操盘 用户原文）
  fs.readFileSync('_formula_usub.txt','utf8'),
  // 6) 库内 UMAIN（界点顶底重建）
  "VAR7:=EMA(MAX(CLOSE-REF(CLOSE,1),0),34,1);\n操盘:MA(CLOSE,6),COLORWHITE;\nK:=EMA(VAR7,5)*2, , COLORFF00FF;\n底:TROUGH(2,5,1),COLOR00FF00;\n顶:PEAK(1,5,1),COLORFF00FF;\n界点:(底+顶)/2,COLORYELLOW;\n之字:ZIG(CLOSE,5),COLORRED;\nDRAWICON(CROSS(CLOSE,界点),LOW,'BUY');\nDRAWTEXT(CROSS(CLOSE,界点),LOW,'买'),COLORRED;\nDRAWICON(CROSS(界点,CLOSE),HIGH,'SELL');\nDRAWTEXT(CROSS(界点,CLOSE),HIGH,'卖'),COLORGREEN;",
  // 7) KDJ[60,3,2]
  "N:=60;M1:=3;M2:=2;\nRSV:=(CLOSE-LLV(LOW,N))/(HHV(HIGH,N)-LLV(LOW,N))*100;\nK:SMA(RSV,M1,1);\nD:SMA(K,M2,1);\nJ:3*K-2*D;",
  // 8) 主浪附图（近似）
  "N1:=5;N3:=10;\nMA1:MA(CLOSE,N1);\nMA3:MA(CLOSE,N3);\n主浪:(CLOSE-MA1)/MA1*100,COLORSTICK;"
];

let ok=0,fail=0;
cases.forEach((src,idx)=>{
  const r=TDX.run(src,kl,{});
  const tag='CASE'+(idx+1);
  if(r.rc!==0){fail++;console.log(tag+' ERR: '+r.err);return;}
  const dN=r.draws?r.draws.length:0;
  const lN=r.lines?r.lines.length:0;
  const dinfo=(r.draws||[]).map(d=>d.type+(d.cond?('('+d.cond.filter(Boolean).length+')'):'')).join(',');
  ok++;
  console.log(tag+' OK lines='+lN+' draws='+dN+' ['+dinfo+']');
});
console.log('\nSUMMARY ok='+ok+' fail='+fail);
process.exit(fail?1:0);
