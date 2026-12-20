/*! visi 0.2.0 core (github.com/joshkim456/visi), MIT License, Copyright (c) 2026 joshkim456.
   Bundled for Local AI: only the plain WebGL part, without React. The full license is at the end. */
(()=>{var R=(e,t)=>()=>(e&&(t=e(e=0)),t);var ds=(e,t)=>()=>(t||e((t={exports:{}}).exports,t),t.exports);var Ko,Lt,Vo,tt,Jo,Rt,ye,Xo,jo,ge,Zo,S,Pt,Ce,Ft,Qo,ea,_t,Ee,ot,ta,oa,aa,na,sa,ia,at,j=R(()=>{Ko={fur:.4,flow:.2,ballSize:.7,spikeSize:1.3,waveLength:.6,spins:2,chin:.45,glow:.7,soft:.5},Lt=.45,Vo=.3,tt=.3,Jo=.1,Rt={height:.92,width:1.15},ye=[[.74,.6,.8],[.74,.4,.62],[.94,.36,.5],[.96,.4,.4],[.97,.55,.22],[1,.9,.12]],Xo=[.97,.5,.13],jo=[1,.86,.25],ge=[{x:0,depth:.03,radius:.05,color:Xo},{x:-.25,depth:.03,radius:.035,color:jo},{x:.25,depth:.03,radius:.035,color:jo},{x:0,depth:.11,radius:.085,color:Xo},{x:-.62,depth:.21,radius:.12,color:[.64,.55,.84]},{x:.77,depth:.22,radius:.11,color:[.72,.64,.88]},{x:.3,depth:.25,radius:.085,color:[.8,.76,.42]},{x:-.53,depth:.33,radius:.13,color:[.5,.62,.86]},{x:.3,depth:.35,radius:.12,color:[.56,.82,.62]},{x:0,depth:.47,radius:.16,color:[.5,.82,.86]}],Zo=.34,S={centre:{x:0,y:0},radius:.125,spikeGap:.045,spikeHeight:.2,pace:.78,ease:7,landing:6,spinPace:.6,spinLanding:5,wobbleHz:2.3,wobbleDamping:.17,wobblePush:.55,stirPush:.07,waveKnock:2.2,wavePace:[.8,1.5],waveGap:.2,eyeReach:.64,eyeRise:.2},Pt=.11,Ce={shut:30,open:12},Ft={x:.108,y:.048},Qo=.035,ea=.06,_t={x:.03,y:.022},Ee={swing:24,slide:.2,wander:.1},ot={hz:3.1,damping:.3,kick:9},ta=.5,oa=.35,aa=1.15,na=.022,sa=.5,ia=.6,at=.155});function It(e,t){let[o,a,n]=e,s=.299*o+.587*a+.114*n,h=.596*o-.274*a-.322*n,r=.211*o-.523*a+.312*n,i=t*Math.PI/180,c=Math.cos(i)*h-Math.sin(i)*r,l=Math.sin(i)*h+Math.cos(i)*r,f=m=>Math.min(1,Math.max(0,m));return[f(s+.956*c+.621*l),f(s-.272*c-.647*l),f(s-1.106*c+1.703*l)]}function K(e,t,o){let a=[e,t,o];return us.flatMap((n,s)=>a[n].map(h=>Math.min(1,Math.max(0,h+fs[s]))))}function Ne(e){return{...e,ramp:[...e.ramp],body:[...e.body]}}function We(e,t){for(let o of Object.keys(e)){let a=e[o];if(typeof a=="number")t[o]=a;else{let n=t[o];for(let s=0;s<a.length;s++)n[s]=a[s]}}return t}function la(e,t,o,a,n,s,h){let r=s/h;for(let i=0;i<h;i++)t=(t+a*a*(o-e)*r)/(1+2*n*a*r),e+=t*r;return[e,t]}function Ot(e,t,o,a){if(o<=0)return;let n=W.settle/Math.max(.05,a),s=nt.get(e);s||nt.set(e,s={});let h=Math.max(1,Math.ceil(o*240));for(let r of Object.keys(t)){let i=t[r],c=e[r];if(typeof i!="number"||c===void 0||c===i&&!s[r])continue;let l=ps.includes(r)&&!ra.has(r),f=n*(ra.has(r)?W.eyes:l?W.shapes:1),[m,w]=la(c,s[r]??0,i,f,l?W.shapeDamping:1,o,h);e[r]=m,s[r]=w}}function ha(e,t,o,a){if(o<=0)return;Ot(e,t,o,a);let n=W.settle/Math.max(.05,a),s=Math.max(1,Math.ceil(o*240)),h=Bt.get(e);h||Bt.set(e,h={ramp:[],body:[]});for(let r of ms){let i=e[r],c=t[r];for(let l=0;l<c.length;l++){let[f,m]=la(i[l],h[r][l]??0,c[l],n*W.colours,1,o,s);i[l]=f,h[r][l]=m}}}function ca(e,t){We(t,e),nt.delete(e),Bt.delete(e)}function da(e,t){Object.assign(e,t),nt.delete(e)}function Dt(e,t,o,a,n=0){for(let s=0;s<e.length;s+=3){let h=s/3,r=n+o*(Math.sin(t*.47+h*1.3)+.6*Math.sin(t*.83+h*2.9)),[i,c,l]=It([e[s],e[s+1],e[s+2]],r);a[s]=i,a[s+1]=c,a[s+2]=l}return a}var q,us,fs,Z,Q,he,ps,nt,ms,ra,Bt,W,ce=R(()=>{j();q=["calm","warm","curious","unsure","delighted","startled","angry","deflated","docile","disdainful","neutral"];us=[0,0,0,0,1,1,1,2,2,2],fs=[0,.12,.12,-.04,0,.1,-.08,.06,-.06,0];Z={eyeWide:1,eyeTall:1,eyeTilt:0,eyeSize:1,uneven:0,lidTop:2,lidTopLean:0,lidBottom:2,lidBottomLean:0,glow:1,gazeX:0,gazeY:0},Q={headWide:1,headTall:1,shoulders:1,chin:0,sag:0,lift:0,nod:0,roll:0,lean:0,sprout:0,sproutAt:0,sproutSpread:.3,sproutTall:.08,sproutFat:.02,sproutBud:0,sproutBeat:4,sproutDroop:0,sproutCount:7,sproutUp:0,sproutJolt:0,fur:.5,furPace:.6,furLength:.6,furUp:0,furRag:1,furFine:1,furOften:.8,flowX:.5,flowY:.5,swirl:.2,flowPace:1,hue:0,hueTake:1,bounce:0,dart:0,tremble:0,pop:0},he={calm:{...Z,...Q,ramp:[.2,.3,.78,.22,.42,.9,.26,.55,.96,.36,.68,.98,.5,.8,.99,.68,.9,1],body:K([.55,.8,.98],[.36,.56,.94],[.34,.4,.86]),fur:.5,furPace:.6,furLength:.6},warm:{...Z,...Q,ramp:ye.flat(),body:ge.flatMap(e=>[...e.color]),eyeWide:1.18,eyeTilt:-19,eyeSize:1.12,lidBottom:.3,lidBottomLean:.2,headWide:1.05,headTall:.98,chin:.25,shoulders:1.02,sag:.012,nod:.04,roll:.06,lean:.02,pop:-.5,fur:.4,furPace:.4,furRag:.6,furFine:1.1,furOften:.5,furLength:.9,flowX:.2,flowY:.7,swirl:.3},curious:{...Z,...Q,ramp:[.72,.55,.96,.55,.55,.98,.4,.7,.98,.34,.86,.9,.46,.92,.7,.76,.96,.45],body:K([.6,.94,.58],[.4,.78,.94],[.62,.56,.96]),eyeWide:1.05,eyeTall:1.14,eyeTilt:-13,eyeSize:1.1,uneven:.32,headTall:1.04,shoulders:.97,sag:-.008,lift:.01,nod:.03,roll:.24,lean:.04,pop:.5,fur:.9,furPace:1.1,furFine:.9,furOften:.7,furLength:.35,flowX:1.6,flowY:.3,swirl:.3},unsure:{...Z,...Q,ramp:[.74,.73,.8,.69,.66,.82,.66,.7,.78,.68,.77,.71,.74,.81,.64,.82,.83,.6],body:K([.76,.8,.64],[.68,.7,.8],[.64,.66,.84]),eyeTall:.96,eyeTilt:-21,uneven:.12,lidTop:.7,lidTopLean:-.3,headWide:.98,headTall:.98,chin:.1,shoulders:.94,sag:.02,lift:-.01,nod:.03,roll:-.09,lean:-.02,dart:1,pop:-.3,fur:.8,furPace:.9,furRag:3,furFine:.9,furOften:.9,furLength:.22,flowX:-.6,flowY:.2,swirl:.9},delighted:{...Z,...Q,ramp:[1,.56,.76,1,.45,.6,1,.5,.4,1,.66,.25,1,.83,.2,1,.95,.36],body:K([1,.86,.26],[1,.58,.36],[1,.48,.66]),eyeWide:1.25,eyeTall:1.1,eyeTilt:-25,eyeSize:1.28,lidBottom:.05,lidBottomLean:.3,headWide:1.1,headTall:1.02,chin:.4,shoulders:1.04,sag:-.03,lift:.02,nod:-.04,lean:.05,bounce:1,pop:1,fur:1.2,furPace:1.4,furRag:1.2,furFine:1.1,furOften:1,furLength:.7,furUp:1,flowX:.8,flowY:1.4,swirl:1.2},startled:{...Z,...Q,ramp:[.96,.98,1,.8,.93,1,.7,.9,.98,.8,.95,.86,.95,.97,.7,1,.95,.56],body:K([.96,.96,.7],[.76,.92,.96],[.86,.9,1]),eyeWide:1.08,eyeTall:1.24,eyeTilt:-25,eyeSize:1.5,headWide:.93,headTall:1.15,shoulders:.9,sag:-.05,lift:.03,nod:-.06,lean:-.03,sprout:1,sproutSpread:.2,sproutTall:.07,sproutFat:.024,sproutBeat:26,pop:1.6,sproutJolt:1,fur:1.7,furPace:2.6,furRag:2.6,furFine:.8,furOften:1,furLength:.3,furUp:1,flowX:0,flowY:3,swirl:.2},angry:{...Z,...Q,ramp:[1,.8,.26,1,.5,.15,.98,.28,.12,.9,.14,.14,.79,.08,.2,.62,.05,.22],body:K([.8,.1,.16],[.93,.24,.12],[.6,.06,.24]),eyeWide:1.15,eyeTall:1.05,eyeTilt:-25,eyeSize:1.3,lidTop:.42,lidTopLean:.42,lidBottom:2,headWide:1.14,headTall:.94,chin:.55,shoulders:1.06,sag:-.045,lift:-.02,nod:.1,lean:.05,tremble:.5,pop:-1,sprout:1,sproutSpread:.8,sproutTall:.03,sproutFat:.009,sproutCount:13,sproutBud:0,sproutBeat:9,sproutUp:1,fur:1.8,furPace:2.2,furRag:1.6,furFine:1.5,furOften:1,furLength:.5,furUp:1,flowX:0,flowY:2.4,swirl:.15,hueTake:.38},deflated:{...Z,...Q,ramp:[.5,.56,.7,.46,.52,.68,.42,.5,.66,.42,.52,.62,.46,.56,.6,.52,.6,.6],body:K([.5,.58,.6],[.44,.5,.64],[.4,.44,.6]),eyeWide:1.1,eyeTall:.8,eyeTilt:5,eyeSize:.95,lidTop:.3,lidTopLean:-.4,gazeY:-.9,headWide:.97,headTall:.94,chin:.5,shoulders:.88,sag:.06,lift:-.045,nod:.2,roll:.1,lean:-.04,sproutCount:3,sprout:1,sproutAt:3.1416,sproutSpread:.34,sproutTall:.008,sproutFat:.012,sproutBud:.016,sproutBeat:1.3,pop:-.8,fur:.25,furPace:.3,furRag:.5,furFine:1.3,furOften:.1,furLength:.8,furUp:-1,flowX:0,flowY:-.5,swirl:0},docile:{...Z,...Q,ramp:[.3,.68,.52,.36,.74,.54,.45,.8,.56,.56,.86,.6,.68,.9,.66,.8,.95,.74],body:K([.72,.92,.68],[.44,.78,.58],[.34,.66,.56]),eyeTall:.84,eyeSize:.85,gazeY:.45,headWide:.99,headTall:.98,chin:.2,shoulders:.95,sag:.018,lift:-.012,nod:.12,lean:-.03,pop:-.3,fur:.35,furPace:.35,furRag:.4,furFine:1.1,furOften:.4,furLength:1.1,flowX:.15,flowY:.3,swirl:.1},disdainful:{...Z,...Q,ramp:[.36,.22,.58,.44,.23,.6,.53,.25,.62,.62,.3,.64,.7,.4,.7,.78,.54,.8],body:K([.72,.46,.74],[.5,.26,.62],[.36,.22,.52]),eyeWide:1.2,eyeTilt:-15,eyeSize:1.05,lidTop:.15,gazeY:-.3,headTall:1.02,chin:.1,shoulders:1.03,lift:.012,nod:-.1,lean:-.02,pop:.3,fur:.6,furPace:.35,furRag:.3,furFine:1.2,furOften:.2,furLength:.5,furUp:-1,flowX:0,flowY:-.25,swirl:.05},neutral:{...Z,...Q,ramp:[.72,.64,.46,.76,.68,.5,.8,.73,.54,.84,.78,.59,.88,.83,.65,.92,.88,.72],body:K([.9,.85,.66],[.82,.75,.56],[.74,.66,.5]),eyeWide:1.19,eyeSize:1.05,fur:.5,furPace:.7,furRag:.8,furOften:.6,furLength:.6,flowX:.4,flowY:.4,swirl:.15,hueTake:1.4}};ps=["headWide","headTall","shoulders","chin","sag","lift","nod","roll","lean","eyeWide","eyeTall","eyeTilt","eyeSize","uneven","lidTop","lidTopLean","lidBottom","lidBottomLean"],nt=new WeakMap,ms=["ramp","body"],ra=new Set(["eyeWide","eyeTall","eyeTilt","eyeSize","uneven","lidTop","lidTopLean","lidBottom","lidBottomLean","gazeX","gazeY"]),Bt=new WeakMap,W={settle:4.74,eyes:1.5,shapes:1.15,colours:.8,shapeDamping:.7,over:.7,least:.2,most:2}});function pa(e,t){return e==="speaking"||e==="listening"&&t!==void 0&&ws.includes(t)}function ma(){let e={};for(let o of ze)e[o]={value:0,speed:0,to:0,hz:v.settle,damping:1,due:[]};let t={};for(let o of fe)t[o]=0;return{since:0,springs:e,way:{},side:-1,waits:t,trail:{x:0,y:0,vx:0,vy:0},swell:{value:0,speed:0},ripple:null,blink:null,voice:{level:0,amount:0,clock:0,quiet:D.breath,side:-1,quick:st(),head:st(),phrase:st(),tilt:st()}}}function wa(e,t=Math.random,o=fe){let a=o.filter(s=>e.waits[s]===0),n=t()*a.reduce((s,h)=>s+qe[h].weight,0);for(let s of a)if(n-=qe[s].weight,n<0)return s;return a[a.length-1]}function rt({pleasure:e,arousal:t}){let o=h=>Math.min(1,Math.max(-1,h)),a=Math.max(0,o(t)),n=Math.max(0,-o(t)),s=n*Math.max(0,-o(e));return{size:1+v.sizeHigh*a+v.sizeSad*s,speed:(1+v.fasterHigh*a)/(1+v.slowerLow*n)}}function ga(e,t,o=1){let a=qe[e];return a.stroke?a.stroke.at/ya(t,o)/v.fps:0}function gs(e,t,o=1){return qe[e].lag.head/v.fps+ga(e,t,o)}function Ht(e,t,o,a=Math.random,n=1,s=0,h={}){let r=Math.max(0,h.size??1);if(!(n>0)||!(r>0))return!1;let i=qe[t],c=b=>a?1+b*(2*a()-1):1,f=rt(o).size*r*c(v.sizeSpread),m=c(v.lengthSpread)/ya(o,h.speed),w=s==="preparation"?(i.stroke?.at??0)*m/v.fps:s,p=1;Object.keys(i.moves).some(b=>ua.has(b))&&(p=e.side=h.side??-e.side);let d=1;i.turns&&(d=-(e.way[t]??-1),e.way[t]=d),e.since=0;let u=(b,y)=>b/v.fps+Math.max(0,y*m/v.fps-w),g=i.beat===null?null:u(i.lag.head,i.beat);e.ripple=g===null||!i.stroke?null:{from:u(i.lag.head,i.stroke.at),at:g,up:-i.stroke.way*d,across:i.stroke.way===0?p:0,speed:1/m},e.blink=g!==null&&i.blink&&a&&a()<i.blink?g+v.blinkAfter*m/v.fps:null;for(let b of ze){let y=e.springs[b];if(b==="squint"){let A=i.stroke,F=A?Math.abs(i.moves.nod?.find($=>$.at===A.at)?.to??0):0;if(!A||g===null||A.way===0||i.moves.wide||F===0){y.due=[{time:0,to:0,hz:v.settle,damping:1}];continue}y.due=[{time:Math.max(0,u(i.lag.head,A.at)-v.squintAhead),to:-A.way*d*F*v.squint*f*Math.sqrt(n),hz:v.squintHz/m,damping:v.squintDamping},{time:u(i.lag.head,(i.beat??0)+v.squintHold),to:0,hz:v.squintBack/m,damping:1}];continue}if(b==="push"){let A=g;y.due=A===null?[{time:0,to:0,hz:v.pushBack,damping:1}]:[{time:A,to:f,hz:v.pushHz,damping:1},{time:A+v.pushFrames*m/v.fps,to:0,hz:v.pushBack,damping:1}];continue}let M=i.moves[b];if(!M){y.due=[{time:0,to:0,hz:v.settle,damping:1}];continue}let x=ys[b],T=x?i.lag[x]:0,L=x==="eyes"?Math.sqrt(n):n,E=de[b]*(b==="pause"?1:f*(ua.has(b)?p:d)*L),oe=M.filter((A,F)=>F===M.length-1||M[F+1].at*m/v.fps>w);y.due=oe.map(A=>({time:u(T,A.at),to:A.to*E,hz:Math.min(v.fastest,(A.hz??v.hz)/m),damping:A.damping??1}))}for(let b of fe)e.waits[b]=Math.max(0,e.waits[b]-1);return e.waits[t]=i.rest,!0}function ba(e,t,o,a,n,s={},h=Math.random){if(!n||!(n>0))return void Ht(e,o,a,h,1,"preparation",s);let r=gs(o,a,s.speed);if(n>=r)return void t.push({name:o,options:s,wait:n-r});Ht(e,o,a,h,1,Math.min(ga(o,a,s.speed),r-n),s)}function xa(e,t,o,a,n=Math.random){for(let s=0;s<t.length;s++){let h=t[s];h.wait-=a,!(h.wait>0)&&(t.splice(s--,1),Ht(e,h.name,o,n,1,-h.wait,h.options))}}function va(e){let t=e.ripple;return t?{wait:t.at-e.since,begun:e.since>=t.from,up:t.up,across:t.across,speed:t.speed}:null}function Ma(e){e.ripple=null}function ka(e){return e.blink===null||e.since<e.blink?!1:(e.blink=null,!0)}function Sa(e,t,o){e.voice.level=t===null?null:Math.min(1,Math.max(0,t)),e.voice.amount=Math.max(0,o)}function bs(e){let{syllables:t,phrases:o,breaths:a}=D.babble,n=e%(o.reduce((r,i)=>r+i,0)+a.reduce((r,i)=>r+i,0)),s=0;for(;n>=o[s]+a[s];)n-=o[s]+a[s++];if(n>=o[s])return 0;let h=.5-.5*Math.cos(2*Math.PI*t*n);return(.75+.25*Math.sin(1.7*e))*(.4+.6*h)}function it(e,t,o,a,n){let s=2*Math.PI*o;e.speed=(e.speed+s*s*(t-e.value)*n)/(1+2*a*s*n),e.value+=e.speed*n}function Aa(e){let{head:t,phrase:o,tilt:a}=e.voice;return{nod:D.nod*t.value,lift:D.rise*o.value-D.drop*t.value,roll:D.roll*a.value}}function lt(e){e.ripple=null,e.blink=null,e.voice.level=0;for(let t of ze){let o=e.springs[t];!o.due.length&&o.to===0||(o.due=[],o.to=0,o.hz=v.settle,o.damping=1)}}function Ta(e){lt(e);for(let o of ze)e.springs[o].value=e.springs[o].speed=0;e.trail.x=e.trail.y=e.trail.vx=e.trail.vy=0,e.swell.value=e.swell.speed=0;let t=e.voice;for(let o of[t.quick,t.head,t.phrase,t.tilt])o.value=o.speed=0;t.quiet=D.breath}function fa(e){let t=e.springs,o=Aa(e);return{down:P.nod*(t.nod.value+o.nod)/de.nod-P.lift*(t.lift.value+o.lift)/de.lift+P.sag*t.sag.value/de.sag,across:P.roll*(t.roll.value+o.roll)/de.roll+P.turn*t.turn.value/de.turn+P.sway*t.sway.value/de.sway}}function Ct(e,t){if(t<=0)return;let o=Math.ceil(t/v.step),a=t/o;for(let c=0;c<o;c++){e.since+=a;for(let b of ze){let y=e.springs[b];for(;y.due.length&&y.due[0].time<=e.since;){let x=y.due.shift();y.to=x.to,y.hz=x.hz,y.damping=x.damping}let M=2*Math.PI*y.hz;y.speed=(y.speed+M*M*(y.to-y.value)*a)/(1+2*y.damping*M*a),y.value+=y.speed*a}let l=e.voice;l.clock+=a;let f=l.level===null?bs(l.clock):l.level;f>0?(l.quiet>=D.breath&&(l.side=-l.side),l.quiet=0):l.quiet+=a;let m=l.quiet<D.breath?l.amount:0;it(l.quick,f*l.amount,D.hz,1,a),it(l.head,f*l.amount,D.headHz,D.headDamping,a),it(l.phrase,m,D.phraseHz,1,a),it(l.tilt,m*l.side,D.phraseHz,1,a);let{down:w,across:p}=fa(e),d=e.trail,u=2*Math.PI*P.hz;d.vx=(d.vx+u*u*(p-d.x)*a)/(1+2*P.damping*u*a),d.vy=(d.vy+u*u*(w-d.y)*a)/(1+2*P.damping*u*a),d.x+=d.vx*a,d.y+=d.vy*a;let g=e.swell;g.speed=(g.speed+u*u*(Math.sqrt(w*w+p*p)-g.value)*a)/(1+2*P.damping*u*a),g.value+=g.speed*a}for(let c of ze){let l=e.springs[c],f=v.rest*de[c];!l.due.length&&l.to===0&&Math.abs(l.value)<f&&Math.abs(l.speed)<10*f&&(l.value=l.speed=0)}let n=e.voice;if(n.level===0&&n.quiet>=D.breath)for(let c of[n.quick,n.head,n.phrase,n.tilt])Math.abs(c.value)<v.rest&&Math.abs(c.speed)<10*v.rest&&(c.value=c.speed=0);let{down:s,across:h}=fa(e),r=e.trail;s===0&&h===0&&Math.max(Math.abs(r.x),Math.abs(r.y))<P.rest&&Math.max(Math.abs(r.vx),Math.abs(r.vy))<10*P.rest&&(r.x=r.y=r.vx=r.vy=0);let i=e.swell;s===0&&h===0&&Math.abs(i.value)<P.rest&&Math.abs(i.speed)<10*P.rest&&(i.value=i.speed=0)}function za(e,t){let{x:o,y:a}=e.trail,n=Math.hypot(o,a),s=(c,l)=>n>0?ue(c*n,l)/n:c,h=s(P.colour,P.colourMost),r=s(P.front,P.frontMost);t.flowX=h*o,t.flowY=-h*a,t.swirl=P.swirl*t.flowY;let i=P.fur*e.swell.value;return t.fur=(1+ue(i,i<0?P.furLeast:P.furMost))*(1+D.fur*Math.max(0,e.voice.quick.value)),t.slideX=r*o,t.slideY=-r*a,t}function Ra(e,t){let o=Math.max(1,Math.abs(t));return ue(t+ue(e.springs.turn.value,v.turnMost),[o,o+.2])}function ue(e,[t,o]){let a=Math.abs(e);return a<=t?e:Math.sign(e)*(t+(o-t)*Math.tanh((a-t)/(o-t)))}function Fa(e,t,o){We(e,o);let a=t.springs,n=ue(a.wide.value,v.wideMost),s=ue(a.squint.value,v.squintMost),h=Aa(t);return o.nod+=a.nod.value+h.nod,o.lift+=a.lift.value+h.lift,o.roll+=a.roll.value+h.roll,o.gazeX+=ue(a.gazeX.value,v.gazeMost),o.gazeY+=ue(a.gazeY.value,v.gazeMost),o.eyeSize*=(1+v.wideSize*n)*(1+v.squintSize*s),o.eyeTall*=(1+v.wideTall*n)*(1+v.squintTall*s),o.lidTop+=v.wideLids*n,o.lidBottom+=v.wideLids*n,o.sag+=a.sag.value-D.shoulders*t.voice.phrase.value,o.lean+=a.lean.value+D.lean*t.voice.phrase.value,o}var fe,ws,ze,ua,ys,de,v,P,D,be,V,qe,st,ya,Ea,Nt,La,Pa,Ye=R(()=>{ce();fe=["up-nod","hard-nod","soft-nod","small-beat","eye-lead","body-lift","reverse","gap","hold","take","shake","tilt","look-away","glance","lean-in"],ws=["soft-nod","tilt","shake","glance"];ze=["nod","lift","roll","turn","gazeX","gazeY","wide","squint","sag","lean","sway","pause","push"],ua=new Set(["roll","turn","gazeX","sway"]),ys={nod:"head",lift:"head",roll:"head",turn:"head",gazeX:"eyes",gazeY:"eyes",wide:"eyes",squint:"eyes",sag:"body",lean:"body",sway:"body",pause:null,push:null},de={nod:.065,lift:.01,roll:.05,turn:.3,gazeX:1,gazeY:1,wide:1,squint:1,sag:.014,lean:.012,sway:.012,pause:1,push:1},v={fps:24,hz:4.5,settle:2.2,fastest:20,sizeHigh:.8,sizeSad:.4,fasterHigh:1,slowerLow:.4,sizeSpread:.12,lengthSpread:.1,wideSize:.2,wideTall:.08,wideLids:.5,squint:.5,squintTall:.12,squintSize:.06,squintAhead:.06,squintHold:2,squintHz:5,squintDamping:1.25,squintBack:3,blinkAfter:6,flowPush:3,pushHz:7,pushBack:1.8,pushFrames:3,gazeMost:[1.2,2],wideMost:[1,1.6],squintMost:[1,1.5],turnMost:[.6,1],rest:1e-4,step:1/240},P={hz:2,damping:.5,nod:.5,lift:.5,sag:.25,roll:.5,turn:.5,sway:.5,colour:.12,swirl:.6,colourMost:[.25,.5],fur:.2,furMost:[.5,1],furLeast:[.25,.5],front:.08,frontMost:[.2,.35],rest:1e-4},D={hz:6,headHz:2.2,headDamping:.6,phraseHz:.9,breath:.5,fur:.14,push:.7,nod:.012,drop:.0015,rise:.004,shoulders:.004,lean:.006,roll:.02,babble:{syllables:4.6,phrases:[2.3,1.4,3.1],breaths:[.6,.55,.8]}},be=2.6,V=v.settle,qe={"up-nod":{evokes:"Lift, openness, a bright or asking tone.",why:"Richard Williams's up accent. Graf 2002 found a small dip then a rise at the start of most sentences (one speaker). The asking tone is an inference.",when:"The first stress of a sentence. Questions.",lag:{eyes:0,head:2,body:4},stroke:{at:4,way:-1},beat:8.5,weight:2,rest:1,moves:{gazeY:[{at:0,to:.5},{at:11,to:0}],nod:[{at:0,to:.35,hz:3},{at:4,to:-1},{at:8.5,to:0,hz:be}],lift:[{at:0,to:-.3,hz:3},{at:4,to:1},{at:8.5,to:0,hz:be}],roll:[{at:4,to:.35},{at:8.5,to:0,hz:be}],sag:[{at:4,to:-.4},{at:8.5,to:0,hz:V}]}},"hard-nod":{evokes:"Force and certainty.",why:"Williams's hard accent. Kelly: the biggest move of a line lands on its operative word.",when:"Once a line at most, on the word that matters most. High-arousal lines.",lag:{eyes:0,head:2,body:3},stroke:{at:4,way:1},beat:8,weight:1.5,rest:1,blink:.5,moves:{gazeY:[{at:0,to:-.5},{at:10,to:0}],nod:[{at:0,to:-.15,hz:3},{at:4,to:1,hz:3.4,damping:.5},{at:9,to:0,hz:3}],lift:[{at:0,to:.15,hz:3},{at:4,to:-.8,hz:3.4,damping:.5},{at:9,to:0,hz:3}],sag:[{at:4,to:.5},{at:9,to:0,hz:V}]}},"soft-nod":{evokes:"Gentleness, agreement, thought.",why:"Williams's soft accent. Thomas and Johnston: the same head move played slowly reads as thoughtful.",when:"Mid-phrase, where the line keeps flowing. Calm, warm and deflated lines.",lag:{eyes:0,head:3,body:5},stroke:{at:4,way:1},beat:9.15,turns:!0,weight:2,rest:1,moves:{gazeY:[{at:0,to:-.3,hz:3},{at:12,to:0,hz:1.5}],nod:[{at:0,to:-.1,hz:2.5},{at:4,to:.7,hz:3.2},{at:9.1,to:0,hz:2.5}],lift:[{at:0,to:.1,hz:2.5},{at:4,to:-.5,hz:3.2},{at:9.1,to:0,hz:2.5}],roll:[{at:4,to:.4,hz:3.2},{at:9.1,to:0,hz:2.5}],turn:[{at:4,to:.25,hz:3.2},{at:9.1,to:0,hz:2.5}],sag:[{at:4,to:.3,hz:2},{at:9.1,to:0,hz:1.6}]}},"small-beat":{evokes:"Rhythm, keeping time, no emphasis.",why:"Kelly: lesser stresses get a small head move. Graf 2002: about 40% of accents carry a clear nod.",when:"The other stressed words in a line.",lag:{eyes:0,head:1.5,body:3},stroke:{at:0,way:1},beat:3,weight:3,rest:1,moves:{nod:[{at:0,to:.4,hz:5},{at:3,to:0,hz:3.6}],lift:[{at:0,to:-.3,hz:5},{at:3,to:0,hz:3.6}],turn:[{at:0,to:.3,hz:5},{at:3,to:0,hz:3.6}]}},"eye-lead":{evokes:"Thought. It decided before it moved.",why:"Lasseter 1994: lead with the eyes. The Disney gaze robot.",when:"The start of a line or a change of thought.",lag:{eyes:0,head:3,body:5},stroke:{at:0,way:1},beat:4.5,weight:1.5,rest:1,moves:{gazeY:[{at:0,to:-1},{at:9,to:0,hz:3}],gazeX:[{at:0,to:.5},{at:9,to:0,hz:3}],turn:[{at:0,to:.45},{at:4.5,to:0,hz:be}],nod:[{at:0,to:.7},{at:4.5,to:0,hz:be}],lift:[{at:0,to:-.5},{at:4.5,to:0,hz:be}],sag:[{at:0,to:.3},{at:4.5,to:0,hz:V}]}},"body-lift":{evokes:"A breath in, energy gathering.",why:"Johnston note 7: the body lifts four frames before the word. Takayama 2011: showing forethought raised readability and appeal.",when:"Just before the main word of an excited line.",lag:{body:0,eyes:2,head:4},stroke:{at:0,way:-1},beat:5,weight:1.5,rest:1,moves:{sag:[{at:0,to:-1},{at:9,to:0,hz:V}],lean:[{at:0,to:1},{at:9,to:0,hz:V}],gazeY:[{at:0,to:.4},{at:7,to:0}],nod:[{at:0,to:-.6},{at:5,to:0,hz:V}],lift:[{at:0,to:.8},{at:5,to:0,hz:V}]}},reverse:{evokes:"A change of mind or attitude.",why:"Larson and Kelly: the strongest tool for a big emotional turn.",when:"The turn in a line. Once in a passage.",lag:{body:0,eyes:1,head:3},stroke:{at:5,way:0},beat:8.5,weight:.7,rest:3,blink:.4,moves:{sway:[{at:0,to:-.5},{at:5,to:1},{at:24,to:0,hz:1}],gazeX:[{at:0,to:-.3},{at:5,to:.6},{at:14,to:0,hz:2}],roll:[{at:0,to:-.5},{at:5,to:1},{at:24,to:0,hz:1}],turn:[{at:0,to:-.4},{at:5,to:.8},{at:24,to:0,hz:1}]}},gap:{evokes:"Suspense, weight on the next word.",why:"Kelly: a pause just before the climax.",when:"Right before the single most important word.",lag:{eyes:5,head:7,body:9},stroke:{at:0,way:-1},beat:4,weight:1,rest:2,moves:{pause:[{at:0,to:1,hz:8},{at:6,to:0,hz:5}],gazeY:[{at:0,to:.3},{at:5,to:0}],nod:[{at:0,to:-.35},{at:4,to:0,hz:V}],lift:[{at:0,to:.4},{at:4,to:0,hz:V}],sag:[{at:0,to:-.25},{at:4,to:0,hz:V}]}},hold:{evokes:"Sincerity. It lets the line land.",why:"Kelly on pause. Lasseter 1994: a full stop looks dead, so one part keeps drifting.",when:"After the line that matters most.",lag:{eyes:0,head:0,body:0},stroke:null,beat:null,weight:.6,rest:3,moves:{pause:[{at:0,to:.85,hz:3},{at:20,to:0,hz:1.5}]}},take:{evokes:"Surprise.",why:"A. Williams 2020: dip, snap to a wide extreme for two frames, settle.",when:"A reaction to something unexpected. Rare.",lag:{eyes:0,head:2,body:4},stroke:{at:4,way:-1},beat:8,weight:.4,rest:3,blink:.6,moves:{gazeY:[{at:0,to:-.5},{at:5,to:.4},{at:10,to:0}],wide:[{at:7,to:1,hz:8},{at:11,to:0,hz:2.5}],nod:[{at:0,to:.8},{at:4,to:-1,hz:8},{at:8,to:0,hz:2}],lift:[{at:0,to:-.7},{at:4,to:1.2,hz:8},{at:8,to:0,hz:2}],sag:[{at:0,to:.6},{at:3,to:-.8,hz:8},{at:7,to:0,hz:V}]}},shake:{evokes:"No. Also very, or not sure.",why:"McClave 2000: speakers' head movements carry meaning, with patterns for intensification and for uncertain statements (abstract read). Kendon 2002 on the head shake, not read.",when:"On the word that refuses or denies. On an intensifier.",lag:{eyes:0,head:0,body:2},stroke:{at:0,way:0},beat:2.5,weight:.8,rest:2,moves:{turn:[{at:0,to:.7,hz:6},{at:2.5,to:-.7,hz:6},{at:5.5,to:.4,hz:6},{at:8.5,to:0,hz:3}],gazeX:[{at:0,to:-.25,hz:6},{at:2.5,to:.25,hz:6},{at:5.5,to:-.15,hz:6},{at:8.5,to:0,hz:3}],sway:[{at:0,to:-.2,hz:4},{at:2.5,to:.2,hz:4},{at:8.5,to:0,hz:V}]}},tilt:{evokes:"A question, doubt, or fondness.",why:"Head tilts are reported to convey interest, uncertainty and questioning (a 2025 review of conversational head gestures, arXiv 2512.03636, snippet read). McClave 2000 links head movement to uncertain statements.",when:"A question. A line it is not sure of. A fond line.",lag:{eyes:0,head:1,body:3},stroke:{at:0,way:0},beat:6,weight:1,rest:2,moves:{roll:[{at:0,to:1,hz:3},{at:14,to:0,hz:1.6}],lift:[{at:0,to:.3,hz:3},{at:14,to:0,hz:1.6}],gazeY:[{at:0,to:.2},{at:12,to:0}],sway:[{at:0,to:-.35,hz:2.5},{at:14,to:0,hz:1.4}]}},"look-away":{evokes:"Thinking. Searching for the word.",why:"Andrist 2013: speakers look away while they think, for about 3.5 seconds, starting before they speak. Lasseter 1994: the eyes lead the head.",when:"Just before an answer. Mid-line, at a word it has to find.",lag:{eyes:0,head:3,body:6},stroke:{at:0,way:0},beat:6,weight:.8,rest:3,moves:{gazeX:[{at:0,to:1},{at:16,to:0,hz:3}],gazeY:[{at:0,to:.6},{at:16,to:0,hz:3}],turn:[{at:0,to:.8,hz:2.6},{at:16,to:0,hz:2.2}],nod:[{at:0,to:-.3,hz:2.6},{at:16,to:0,hz:2.2}],roll:[{at:0,to:.3,hz:2.6},{at:16,to:0,hz:2}]}},glance:{evokes:"This one. That one. A place for each thing it names.",why:"McClave, Kim, Tamer and Mileff 2007: the head takes a new position for each item of a list, in four languages (abstract read). McClave 2000: the head points to what is talked about.",when:"Each item of a list. Each of two alternatives. A thing on the screen.",lag:{eyes:0,head:2,body:4},stroke:{at:0,way:0},beat:4.5,weight:1,rest:0,moves:{gazeX:[{at:0,to:.8},{at:9,to:0,hz:3}],turn:[{at:0,to:.7},{at:10,to:0,hz:2.4}],nod:[{at:0,to:.25},{at:4.5,to:0,hz:be}],sway:[{at:0,to:.4,hz:3},{at:10,to:0,hz:1.8}]}},"lean-in":{evokes:"Interest, closeness, this matters.",why:"Mehrabian's work on immediacy lists a forward lean as a cue of liking and interest (not read). Larson: the body commits before the word.",when:"The word that matters in a warm or earnest line.",lag:{head:0,eyes:1,body:2},stroke:{at:0,way:1},beat:6,weight:.8,rest:2,moves:{wide:[{at:0,to:.25,hz:4},{at:15,to:0,hz:1.6}],lean:[{at:0,to:1,hz:4},{at:16,to:0,hz:1.5}],sag:[{at:0,to:-.3,hz:4},{at:16,to:0,hz:1.5}],nod:[{at:0,to:.35,hz:4},{at:16,to:0,hz:1.6}],lift:[{at:0,to:-.2,hz:4},{at:16,to:0,hz:1.6}]}}},st=()=>({value:0,speed:0});ya=(e,t=1)=>rt(e).speed*Math.min(4,Math.max(.25,t));Ea=()=>({flowX:0,flowY:0,swirl:0,fur:1,slideX:0,slideY:0});Nt=e=>Math.min(1,Math.max(0,e.springs.pause.value)),La=e=>v.flowPush*Math.max(0,e.springs.push.value)+D.push*Math.max(0,e.voice.quick.value);Pa=e=>e.springs.sway.value});function vs(e){let t=xs[e],o={hue:t?.hue??0,flowPace:t?.flow??1};for(let a of _a)o[a]=t?.add[a]??0;for(let a of Ba)o[a]=t?.times[a]??1;for(let a of Ia)o[a]=t?.waves[a]??1;return o}function Oa(e,t,o){We(e,o);let a=typeof t=="string"?ht[t]:t;o.hue+=a.hue*o.hueTake,o.flowPace*=a.flowPace;for(let n of _a)o[n]+=a[n];for(let n of Ba)o[n]*=a[n];for(let n of Ia)o[n]*=a[n];return o}var Wt,_a,Ba,Ia,xs,ht,qt=R(()=>{ce();Wt=["idle","listening","thinking","speaking","working"],_a=["eyeTilt","gazeX","gazeY","nod","roll","lean","lift","sag","swirl"],Ba=["eyeWide","eyeTall","eyeSize","glow","shoulders"],Ia=["fur","furPace","furRag","furFine","furLength"],xs={idle:null,listening:{hue:40,flow:.4,add:{eyeTilt:-15,nod:.07,lean:.07,lift:.01,sag:-.008},times:{eyeWide:1.08,eyeTall:1.14,eyeSize:1.2,shoulders:.98},waves:{fur:1.35,furPace:.3}},thinking:{hue:-40,flow:1.5,add:{eyeTilt:-11,gazeX:.9,gazeY:1.3,nod:-.1,roll:.1,swirl:.5},times:{eyeSize:.96,shoulders:.98},waves:{fur:.8,furPace:1.6,furLength:.6}},speaking:{hue:-20,flow:2.5,add:{nod:.02,lean:.03,lift:.006},times:{eyeTall:1.05,eyeSize:1.1,glow:1.4},waves:{fur:1.05,furPace:1.1}},working:null};ht=Object.fromEntries(Wt.map(e=>[e,vs(e)]))});function Ca(){return{amount:0,speed:0,spin:0,spinSpeed:0,spun:!1,turned:0,wobble:0,wobbleSpeed:0,waves:[{...xe(.4),front:ct},{...xe(.4),front:99}],heading:.4,lead:ct}}function As(e,t,o,a,n,s){let h=2*Math.PI*a,r=t+(h*h*(o-e)-2*n*h*t)*s;return[e+r*s,r]}function Ha(e,t,o,a){let n=Gt(o,a)+Yt;return e.front<=-1-n||e.front>=1+1.1*t+n}function Na(e,t,o,a){return Ha(e.waves[1],t,o,a)?1:Ha(e.waves[0],t,o,a)?0:-1}function Wa(e,t,o,a,n,s,h=1,r=S.spikeGap){for(let l of e.waves)l.front+=s*t*(l.fast??1);e.lead+=s*t;let i=Math.max(S.waveGap,.55*o+.02)+(1-n)*1.8,c=()=>(e.heading+=2.4,e.lead=ct,e.amount>=1&&(e.wobbleSpeed-=S.waveKnock),{...xe(e.heading,a),front:ct});if(e.waves[0].fast===void 0&&e.waves[1].fast===void 0)e.waves[0].front>=i&&(e.waves=[c(),e.waves[0]]);else if(e.lead>=i){let l=Na(e,o,h,r);l>=0&&(e.waves=[c(),e.waves[1-l]])}}function qa(e,t,o,a,n,s){let h=Na(e,o,a,n);if(h>=0){if(t.wait>0)return!1;let c=t.across!==0?xe(t.across>0?0:Math.PI):xe(e.heading,t.up);return e.waves=[{...c,front:Math.min(ks,-1-Gt(a,n)-Yt),fast:t.fast},e.waves[1-h]],!0}if(!t.begun)return!1;let r=e.waves[0].front>=e.waves[1].front?e.waves[0]:e.waves[1],i=1+1.1*o+Gt(a,n)+Yt-r.front;return i>Da*(t.wait+Ss)||(r.front+=Math.min(t.wait>0?i*Math.min(1,s/t.wait):i,Da*s),r.fast=r.fast??1),!1}function Ya(e,t,o,a,n,s,h,r,i,c,l,f=.5,m=1,w=S.spikeGap){let p=t?1:0;if(o!==null)e.amount=o,e.spin=o,e.wobble=0;else if(a)e.amount=p,e.spin=0,e.wobble=0,e.spun=t;else{!t&&e.spun&&(e.spun=!1,e.spin=Math.min(1,Math.max(0,f)),e.spinSpeed=0);let d=Math.max(1,Math.ceil(l/Ms));for(let u=0;u<d;u++){let g=Math.max(-S.pace,Math.min(S.pace,(p-e.amount)*S.landing));e.speed+=(g-e.speed)*Math.min(1,l/d*S.ease),e.amount+=e.speed*(l/d);let b=Math.max(-S.spinPace,Math.min(S.spinPace,((e.spun?0:p)-e.spin)*S.spinLanding));e.spinSpeed+=(b-e.spinSpeed)*Math.min(1,l/d*S.ease),e.spin+=e.spinSpeed*(l/d),!t&&e.spin<0&&(e.spin=0,e.spinSpeed=0),[e.wobble,e.wobbleSpeed]=As(e.wobble,e.wobbleSpeed,S.wobblePush*e.speed-S.stirPush*Math.min(s,4),S.wobbleHz,S.wobbleDamping,l/d)}Math.abs(e.amount-p)<.0015&&Math.abs(e.speed)<.01&&(e.amount=p,e.speed=0),t&&!e.spun&&e.spin>.9985&&(e.spun=!0,e.spin=0,e.spinSpeed=0)}e.amount=Math.min(Math.max(e.amount,0),1),e.turned=e.spin*Ts(.45,.9,e.amount),a?(e.waves=[{...xe(.4),front:.15},{...xe(.4),front:99}],e.lead=.15):Wa(e,h*(1+.6*n),r,i,c,l,m,w)}var Ms,ct,ks,Yt,Da,Ss,xe,Ts,Gt,Ut=R(()=>{j();Ms=1/120,ct=-1.25,ks=-1.05,Yt=.02,Da=8,Ss=.1,xe=(e,t=0)=>{let o=.35*Math.sin(e*1.7),a=Math.sqrt(1-o*o),n={x:Math.cos(e)*a,y:Math.sin(e)*a,z:o},s=Math.abs(t),h=n.x*(1-s)+.18*Math.sin(e)*s,r=n.y*(1-s)+Math.sign(t)*s,i=n.z*(1-s)+.1*s,c=Math.hypot(h,r,i)||1;return{x:h/c,y:r/c,z:i/c}};Ts=(e,t,o)=>{let a=Math.min(Math.max((o-e)/(t-e),0),1);return a*a*(3-2*a)},Gt=(e,t)=>e*(.11+1.2*t)});function Ga(e,t,o,a,n){let s=n*t.flowPace*o*(1+La(a));e.x+=s*t.flowX,e.y+=s*t.flowY,e.swirl+=s*(.4+t.swirl)}function Ua(e,t,o){return o.x=e.x+t.flowX,o.y=e.y+t.flowY,o.swirl=e.swirl+t.swirl,o}function Xt(e,t){return e.front+t.slideX*e.x+t.slideY*e.y}function $a(e,t,o){return{length:e.furLength*t/.6,rag:e.furRag,gap:S.spikeGap*o*e.furFine}}function Xa(e,t,o,a,n){let s=va(e);if(!s)return;let h=$t.pace*Math.sqrt(s.speed)/Math.max(o.furPace,$t.slowest);(qa(t,{...s,fast:h},a.length,a.rag,a.gap,n)||s.wait<-$t.late)&&Ma(e)}var $t,ja=R(()=>{Ye();j();Ut();$t={pace:4,slowest:.2,late:.12}});function jt(e,t,o){let a=Math.max(0,Math.min(1,(o-e)/(t-e)));return a*a*(3-2*a)}function Ka(e,t,{amount:o,radius:a,feel:n,spikiness:s}){let h=Math.max(t.wide,t.half),r=jt(.48,.9,o),i=h/.73,c=i+(a/.66-i)*r,l=n.sproutTall*Math.sqrt(t.wide*t.half)/at,f=t.half*n.headTall+2*l+(.2+.12*n.sproutUp)*h,m=jt(.2,.8,n.sprout)*Math.min(1,s/tt)*(1-jt(0,.3,o)),w=Math.max(0,f-i)*m;return{unit:Math.min(e.width,e.height)/(2*(c+.6*w)),lift:-.4*w}}var Va=R(()=>{j()});var Le,Re,Ja,Kt=R(()=>{j();Le=ye.length,Re=ge.length,Ja=`
uniform vec3 uRamp[${Le}];
uniform float uSlide;    // how far the head's bands are pushed by the flow, as a share of the ramp
uniform vec3 uFlowed;    // how far the colours have travelled across, up, and round
uniform vec3 uFlow;      // which way they travel, as a direction, and how hard they swirl
uniform vec4 uPatch[${Re}];      // x, y, radius, unused
uniform vec3 uPatchColor[${Re}];

// A point along the head's ramp, 0 at the crown and 1 at the chin.
vec3 rampAt(float along) {
  float t = clamp(along, 0.0, 1.0) * float(${Le-1});
  vec3 color = uRamp[0];
  for (int i = 1; i < ${Le}; i++) {
    color = mix(color, uRamp[i], clamp(t - float(i) + 1.0, 0.0, 1.0));
  }
  return color;
}

// Where on the ramp a point of the head sits. local.y runs from -1 at the chin
// to 1 at the crown. rim is 0 facing the viewer and 1 at the outline.
float rampPlace(vec3 local, float rim) {
  // The outline reads a little further up the ramp, so the bands curve with the head.
  // The colours never sit still. They are twisted round the middle of the head
  // by the feeling's swirl, and ripples of colour travel the way it flows.
  float twist = uFlow.z * 0.9 * sin(uFlowed.z * 1.7 - 2.4 * length(local.xy));
  float c = cos(twist), s = sin(twist);
  vec2 at = vec2(c * local.x - s * local.y, s * local.x + c * local.y);
  float slide = uSlide * (uFlow.x * sin(3.2 * at.x - 3.0 * uFlowed.x + 1.3 * at.y)
    + uFlow.y * sin(3.2 * at.y - 3.0 * uFlowed.y + 1.1 * at.x)
    + 0.35 * sin(uFlowed.z * 1.3 + 2.0 * at.x));
  return (1.0 - at.y) * 0.5 - 0.1 * rim * rim + slide;
}

vec3 headColour(vec3 local, float rim) {
  vec3 color = rampAt(rampPlace(local, rim));
  // The chin's colour runs up the jaw line.
  float jaw = 0.8 * rim * rim * rim * smoothstep(0.1, -0.8, local.y);
  return mix(color, uRamp[${Le-1}], jaw);
}

// p is in figure units, with the head's centre at the origin.
vec3 bodyColour(vec2 p) {
  vec3 sum = vec3(0.0);
  float total = 0.0;
  for (int i = 0; i < ${Re}; i++) {
    vec2 d = p - uPatch[i].xy;
    float w = exp(-dot(d, d) / (uPatch[i].z * uPatch[i].z));
    sum += uPatchColor[i] * w;
    total += w;
  }
  return sum / max(total, 1e-5);
}
`});var Za,Qa,en,tn=R(()=>{j();Za=e=>e.toFixed(5),Qa=72,en=`
uniform float uBall;     // 0 the figure, 1 the ball
uniform float uSpin;     // how far the forming ball has turned, in radians
uniform float uBallR;    // the ball's radius, in units
uniform float uWobble;   // the ball's jiggle. Above 0 it stands taller, below 0 it sits wider
uniform vec4 uWaveA;     // the way a wave runs across the ball, and where its front is along that way
uniform vec4 uWaveB;     // the wave before it, still leaving
uniform float uRag;      // how ragged a wave's front is. 1 is the plain ball's
uniform vec3 uSpike;     // angle between spikes in radians, the tallest spike in units, the wave's length in radii

const vec2 BALL_AT = vec2(${Za(S.centre.x)}, ${Za(S.centre.y)});
const float SPIKE_FILL = 0.92;   // how much of its place in the lattice a spike's foot fills

float hash2(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * 0.1031);
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}

// Set once a pixel in main(): how far the head has become the ball, the ball's
// turn, how far the spikes have come out, and where the eyes are on the ball.
float gShape;
mat3 gSpin;
float gGrow;
vec2 gEyeLeft;
vec2 gEyeRight;
float gEyeClear;

// A turn about an axis leaning a little off upright, so the ball's colours wobble as it spins.
mat3 spinMatrix(float angle) {
  const vec3 a = vec3(0.2873, 0.9578, 0.0);
  float c = cos(angle), s = sin(angle), k = 1.0 - c;
  return mat3(
    c + a.x * a.x * k, a.y * a.x * k + a.z * s, a.z * a.x * k - a.y * s,
    a.x * a.y * k - a.z * s, c + a.y * a.y * k, a.z * a.y * k + a.x * s,
    a.x * a.z * k + a.y * s, a.y * a.z * k - a.x * s, c + a.z * a.z * k);
}

float smax(float a, float b, float k) {
  float h = clamp(0.5 + 0.5 * (a - b) / k, 0.0, 1.0);
  return mix(b, a, h) + k * h * (1.0 - h);
}

float smin(float a, float b, float k) {
  return -smax(-a, -b, k);
}

// How unsettled the ball is. Most while it is half formed, none at either end.
float doughy() {
  return 4.0 * uBall * (1.0 - uBall);
}

// Multiplying a point by this brings the jiggling ball back to a round one.
// Taller means narrower, so it keeps its volume.
vec3 ballStretch() {
  float tall = exp(0.3 * uWobble);
  return vec3(sqrt(tall), 1.0 / tall, sqrt(tall));
}

// The most the surface swells in or out.
float swellMost() {
  return uBallR * (0.035 + 0.13 * doughy());
}

// How far the liquid's surface swells beyond the radius, in a direction. Slow
// rolling lobes. Large while the ball forms, and never quite gone.
float ballSwell(vec3 dir) {
  float roll = sin(dot(dir, vec3(2.1, 1.3, -1.7)) + 1.5 * uClock + 6.0 * uBall)
    + 0.7 * sin(dot(dir, vec3(-1.6, 2.4, 1.1)) * 1.6 - 2.2 * uClock + 2.0);
  return swellMost() * roll / 1.7;
}

// The ball without its spikes, about its own middle.
float ballDistance(vec3 q) {
  vec3 stretch = ballStretch();
  vec3 s = q * stretch;
  float r = length(s);
  return (r - uBallR - ballSwell(s / max(r, 1e-4))) / max(stretch.x, stretch.y);
}

// The middle of the spike nearest a direction, and a number of its own from 0
// to 1. The spikes sit in rows round the ball, each row shifted half a step
// from the one below.
vec4 spikeNear(vec3 dir) {
  float gap = uSpike.x;
  float row = floor(asin(clamp(dir.y, -1.0, 1.0)) / gap + 0.5);
  float lat = clamp(row * gap, -1.5708, 1.5708);
  float count = max(floor(6.2832 * cos(lat) / gap + 0.5), 1.0);
  float pace = 6.2832 / count;
  float shift = mod(row, 2.0) * 0.5 * pace;
  float col = floor((atan(dir.z, dir.x) - shift) / pace + 0.5);
  float lon = col * pace + shift;
  return vec4(cos(lat) * cos(lon), sin(lat), cos(lat) * sin(lon), hash2(vec2(row + 61.0, mod(col, count) + 17.0)));
}

// How far one wave has lifted a spike, 0 to 1. The front is not a straight
// line: it bends, and each spike answers a little early or late. Behind the
// front the spikes stay up for the wave's length, then drop.
float waveLift(vec3 middle, float own, vec4 wave) {
  float bend = 0.07 * sin(dot(middle, vec3(3.1, -2.3, 1.7)) * 2.0 + 1.3 * wave.w)
    + 0.04 * sin(dot(middle, vec3(-2.2, 4.1, 3.3)) * 2.6);
  float behind = wave.w - dot(middle, wave.xyz) + uRag * (bend + (own - 0.5) * 2.4 * uSpike.x);
  float len = uSpike.z * mix(0.7, 1.1, fract(own * 7.31));
  float up = smoothstep(0.0, 1.5 * uSpike.x + 0.02, behind);
  float down = 1.0 - smoothstep(0.5 * len, len, behind);
  // Tallest just behind the front.
  return up * down * (0.75 + 0.25 * exp(-behind / (0.3 * len + 0.02)));
}

// How far the waves have lifted a spike on the figure, 0 to 1, with the same floor as the ball's.
float furLift(vec3 middle, float own) {
  return 0.06 + 0.94 * max(waveLift(middle, own, uWaveA), waveLift(middle, own, uWaveB));
}

// How tall a spike stands, as a share of the tallest.
float spikeLift(vec4 near) {
  float lift = max(waveLift(near.xyz, near.w, uWaveA), waveLift(near.xyz, near.w, uWaveB));
  // Never quite flat, so the whole ball keeps its grain.
  lift = 0.06 + 0.94 * lift;
  // None over the eyes.
  if (near.z > 0.0) {
    vec2 at = near.xy * uBallR;
    lift *= smoothstep(1.0, 1.7, min(length(at - gEyeLeft), length(at - gEyeRight)) / gEyeClear);
  }
  return lift;
}

// How far a point is from the nearest spike or from the ball under it. Below 0
// it is inside. across: sideways from the spike's axis. above: height over the
// ball's surface. tall: the spike's height. A spike is a cone, so it ends in a point.
float spikeGap(float across, float above, float tall) {
  if (tall <= 1e-5) return above;
  float wide = 0.5 * SPIKE_FILL * uSpike.x * uBallR;
  float side = (across / wide + above / tall - 1.0) * wide * tall / sqrt(wide * wide + tall * tall);
  return min(above, side);
}

// One look at the ball along a ray, at one distance. Returns how far that
// point is from the surface, spikes included.
float ballGapAt(vec3 s, out vec4 near, out float tall, out float above) {
  float r = length(s);
  vec3 dir = s / max(r, 1e-4);
  above = r - uBallR - ballSwell(dir);
  tall = 0.0;
  near = vec4(0.0);
  float most = uSpike.y * gGrow;
  if (most <= 0.0 || above >= most) return above;
  near = spikeNear(dir);
  float across = length(dir - near.xyz) * uBallR;
  if (across >= 0.5 * SPIKE_FILL * uSpike.x * uBallR) return above;
  tall = most * spikeLift(near);
  return spikeGap(across, above, tall);
}

// Finds where a ray meets the ball, spikes and all. The spikes are too fine
// and too steep to be found by stepping on a distance, so the ray is walked
// through the layer they stand in, three looks to a spike, and the crossing is
// then narrowed down. o and d are the ray in the ball's own frame.
// Returns x: how solid the pixel is, 0 to 1. y: how high up a spike the point
// is, as a share of the tallest. z: how far the spike it struck has risen, 0
// to 1. foot is the point on the ball's surface under it.
vec3 ballWalk(vec3 o, vec3 d, float edge, out vec3 foot) {
  foot = vec3(0.0);
  vec3 stretch = ballStretch();
  vec3 so = o * stretch;
  vec3 sd = d * stretch;
  float aa = dot(sd, sd), bb = dot(so, sd), cc = dot(so, so);
  float most = uSpike.y * gGrow;
  float outer = uBallR + swellMost() + most + edge;
  float found = bb * bb - aa * (cc - outer * outer);
  if (found <= 0.0) return vec3(0.0);
  float from = (-bb - sqrt(found)) / aa;
  float to = (-bb + sqrt(found)) / aa;
  // Once inside this, the ray is under the surface whatever the swell.
  float inner = uBallR - swellMost() - 0.002;
  float under = bb * bb - aa * (cc - inner * inner);
  if (under > 0.0) to = (-bb - sqrt(under)) / aa;

  // How far the ray passes from the middle sets how fast it crosses spikes.
  float miss = sqrt(max(cc - bb * bb / aa, 0.0));
  float pace = min(uSpike.x / 3.0 * uBallR * uBallR / (max(miss, 1e-4) * sqrt(aa)), (to - from) / 5.0);
  pace = max(pace, (to - from) / ${Qa}.0);

  vec4 near;
  float tall;
  float above;
  float t = from;
  float before = from;
  float nearest = 1.0;
  float nearestAt = from;
  bool hit = false;
  float risen = 0.0;
  for (int i = 0; i <= ${Qa}; i++) {
    t = min(from + pace * float(i), to);
    float gap = ballGapAt(so + sd * t, near, tall, above);
    if (gap < 0.0) { hit = true; break; }
    if (gap < nearest) { nearest = gap; nearestAt = t; }
    before = t;
    if (t >= to) break;
  }
  if (hit) {
    // Narrowed down against the spike that was struck.
    vec4 struck = near;
    float struckTall = tall;
    float outside = before;
    risen = struckTall / max(most, 1e-5);
    for (int i = 0; i < 6; i++) {
      float mid = 0.5 * (outside + t);
      vec3 s = so + sd * mid;
      float r = length(s);
      vec3 dir = s / max(r, 1e-4);
      float over = r - uBallR - ballSwell(dir);
      float gap = spikeGap(length(dir - struck.xyz) * uBallR, over, struckTall);
      if (gap < 0.0) t = mid; else outside = mid;
    }
  } else {
    // A ray that skims the ball between two looks is measured where it passes closest.
    float middle = -bb / aa;
    if (middle > from && middle < to) {
      float gap = ballGapAt(so + sd * middle, near, tall, above);
      if (gap < nearest) { nearest = gap; nearestAt = middle; }
    }
    t = nearestAt;
  }
  vec3 s = so + sd * t;
  float r = length(s);
  vec3 dir = s / max(r, 1e-4);
  float ground = uBallR + ballSwell(dir);
  foot = dir * ground / stretch;
  float high = clamp((r - ground) / max(uSpike.y, 1e-4), 0.0, 1.0);
  return vec3(hit ? 1.0 : 1.0 - smoothstep(0.0, edge, nearest), high, risen);
}
`});function on(e,t,o,a,n){let s=n*n,h=s*n;return((1-3*n+3*s-h)*e+(4-6*s+3*h)*t+(1+3*n+3*s-3*h)*o+h*a)/6}function an(e){let t=e.length,o=[2*e[0][0]-e[1][0],e[1][1]],a=[2*e[t-1][0]-e[t-2][0],2*e[t-1][1]-e[t-2][1]],n=[o,...e,a],s=(l,f)=>on(n[l][0],n[l+1][0],n[l+2][0],n[l+3][0],f),h=(l,f)=>on(n[l][1],n[l+1][1],n[l+2][1],n[l+3][1],f),r=[];for(let l=0;l<t-1;l++)r.push(s(l,0));let i=r[0],c=s(t-2,1);return l=>{if(l<=i)return h(0,0);if(l>=c)return h(t-2,1);let f=0;for(;f<t-2&&l>r[f+1];)f++;let m=0,w=1;for(let p=0;p<32;p++){let d=(m+w)/2;s(f,d)<l?m=d:w=d}return h(f,(m+w)/2)}}var nn=R(()=>{});function sn(e){let t=[];for(let o=0;o<512;o++){let a=-1+2*o/511,n=a<e.mid,s=Math.min(1,n?(e.mid-a)/(e.mid+1):(a-e.mid)/(1-e.mid)),h=n?e.low:e.high;t.push(e.wide*Math.pow(Math.max(0,1-Math.pow(s,h)),1/h))}return t}function pe(e){return{name:e.name,half:e.half,widths:sn(e),full:sn({...e,low:e.low+Es}),wide:e.wide,depth:e.depth,drift:0,pivot:e.pivot*e.half,eyes:{x:e.eyes.fx*e.wide,y:e.eyes.fy*e.half,halfWide:e.eyes.w/2,halfTall:e.eyes.h/2,tilt:e.eyes.tilt,pill:e.eyes.pill,swing:e.eyes.swing}}}var Es,rn,zs,Ls,Rs,Ps,Fs,_s,me,te,ln,dt=R(()=>{Es=1.1;rn={fy:.05,w:.03,h:.052,tilt:0,pill:1,swing:0},zs={fx:.58,fy:-.15,w:.022,h:.022,tilt:0,pill:1,swing:0},Ls={fx:.49,fy:.15,w:.052,h:.036,tilt:0,pill:1,swing:.5},Rs={fx:.42,fy:-.05,w:.058,h:.062,tilt:0,pill:1,swing:0},Ps={fx:.5,fy:.15,w:.052,h:.1,tilt:0,pill:1,swing:0},Fs={fx:.45,fy:-.15,w:.08,h:.08,tilt:0,pill:1,swing:0},_s={fx:.6,fy:0,w:.052,h:.06,tilt:0,pill:1,swing:0},me=1.1,te={small:pe({name:"Small",half:.105,wide:.115,mid:-.1,low:2.1,high:2,depth:me,pivot:-.24,eyes:zs}),capsule:pe({name:"Capsule",half:.19,wide:.105,mid:0,low:3.2,high:3.2,depth:me,pivot:-.42,eyes:Ps}),big:pe({name:"Big",half:.17,wide:.16,mid:-.15,low:2.3,high:2.1,depth:me,pivot:-.41,eyes:Rs}),block:pe({name:"Block",half:.12,wide:.125,mid:.6,low:2.6,high:2.95,depth:me,pivot:-.3,eyes:Ls}),pebble:pe({name:"Pebble",half:.115,wide:.16,mid:-.1,low:1.9,high:1.8,depth:me,pivot:-.26,eyes:{...rn,fx:.41}}),drop:pe({name:"Drop",half:.17,wide:.12,mid:-.35,low:2.2,high:1.55,depth:me,pivot:-.42,eyes:{...rn,fx:.4}}),dome:pe({name:"Dome",half:.13,wide:.135,mid:-.7,low:5,high:2,depth:me,pivot:-.35,eyes:Fs}),loaf:pe({name:"Loaf",half:.095,wide:.19,mid:0,low:3.2,high:3.2,depth:me,pivot:-.16,eyes:_s})},ln=Object.keys(te)});function ve(e,t,o={}){let a=an(t),n=[];for(let i=0;i<512;i++)n.push(a(hn*(1-i/511)));let s=n[511],h=Math.max(...n),r=o.neck??t[0][1];for(let i=0;i<512;i++){let c=n[i]+(r-s)*(1-Math.min(1,Math.max(0,(n[i]-s)/(h-s))));n[i]=r+(c-r)*(o.shoulders??1)}return{name:e,widths:n,top:0,base:-hn,neck:r,widest:Math.max(...n)}}var hn,Me,cn,Vt=R(()=>{nn();hn=.7;Me={mountain:ve("Mountain",[[0,.058],[.025,.066],[.07,.24],[.14,.335],[.3,.385],[.7,.4]],{shoulders:.9}),column:ve("Column",[[0,.06],[.03,.13],[.08,.165],[.2,.175],[.7,.18]],{neck:.045}),square:ve("Square",[[0,.05],[.03,.05],[.05,.085],[.085,.29],[.125,.338],[.3,.35],[.7,.35]],{neck:.047}),longneck:ve("Long neck",[[0,.03],[.1,.032],[.16,.06],[.26,.16],[.45,.22],[.7,.25]]),slight:ve("Slight",[[0,.04],[.04,.1],[.12,.15],[.6,.19]]),shrug:ve("Shrug",[[0,.055],[.02,.062],[.05,.2],[.09,.238],[.16,.25],[.7,.26]]),taper:ve("Taper",[[0,.035],[.05,.045],[.1,.11],[.2,.14],[.45,.17],[.7,.2]])},cn=Object.keys(Me)});function Hs(e){let t=1/0;for(let o=0;o<512;o++){let a=-e.half+2*e.half*o/511,n=a/e.half,s=e.depth*N(U.deep[0],U.deep[1],un(U.deepFrom,U.deepTo,n)),h=e.drift*e.wide*N(1,-1,un(U.driftFrom,U.driftTo,n));for(let r=0;r<32;r++){let i=2*Math.PI*r/32;t=Math.min(t,Math.hypot(e.widths[o]*Math.cos(i),a-e.pivot,h+e.widths[o]*s*Math.sin(i)))}}return t*Os-Ds}function ut(e,t){return Me[t].neck<=Hs(te[e])}function Cs(e){return Qt.find(t=>ne[t].head===e.head&&ne[t].body===e.body)??null}function Ws(e,t,o){let a=eo*o,n=t-ft*t,s=new Float32Array(Jt+1);for(let h=0;h<=Jt;h++){let r=Math.PI*h/Jt,i=Math.sin(r)*a,c=Math.cos(r)*n,l=0,f=4;for(let m=0;m<24;m++){let w=.5*(l+f);Math.abs(c*w)<=t&&i*w<=fn(e,(c*w+t)/(2*t))?l=w:f=w}s[h]=Math.min(1,Ns*l)}return s}function to(e,t){return fn(e.pulls,Math.abs(t-2*Math.PI*Math.round(t/(2*Math.PI)))/Math.PI)}function oo(e){let t=te[e.head],o=Me[e.body],a=Cs(e),n=Math.min(-t.half+(a?ne[a].sink:Bs),t.pivot),s=Float32Array.from(t.widths),h={wide:t.wide,half:t.half,pivot:t.pivot,depth:t.depth,drift:t.drift,eyes:{...t.eyes},top:n,base:n+o.base-o.top,neck:o.neck,widest:o.widest,head:s,full:Float32Array.from(t.full),body:Float32Array.from(o.widths),turn:dn,pulls:Ws(s,t.half,t.wide)},r=Math.asin(Math.min(1,t.eyes.x/mn(h,t.eyes.y)))*180/Math.PI;return h.turn=Math.min(dn,Is-r),h}function pn(e,t,o){let a=(s,h)=>s.map((r,i)=>N(r,h[i],o)),n={};for(let s of Object.keys(e.eyes))n[s]=N(e.eyes[s],t.eyes[s],o);return{wide:N(e.wide,t.wide,o),half:N(e.half,t.half,o),pivot:N(e.pivot,t.pivot,o),depth:N(e.depth,t.depth,o),drift:N(e.drift,t.drift,o),eyes:n,top:N(e.top,t.top,o),base:N(e.base,t.base,o),neck:N(e.neck,t.neck,o),widest:N(e.widest,t.widest,o),head:a(e.head,t.head),full:a(e.full,t.full),body:a(e.body,t.body),turn:N(e.turn,t.turn,o),pulls:a(e.pulls,t.pulls)}}function mn(e,t){let o=Math.min(1,Math.max(0,(t+e.half)/(2*e.half)))*511,a=Math.min(510,Math.floor(o));return N(e.head[a],e.head[a+1],o-a)}function wn(e,t){for(let o=511;o>0;o--){if(e.head[o-1]>=t){let a=e.head[o-1]-e.head[o],n=a>1e-6?(e.head[o-1]-t)/a:0;return-e.half+2*e.half*(o-1+Math.min(1,Math.max(0,n)))/511}if(e.head[o-1]<e.head[o])return-e.half+2*e.half*o/511}return-e.half}function yn(e,t){let{x:o,y:a,halfWide:n,halfTall:s}=e.eyes,h=1/0;for(let c of[a-s,a,a+s])h=Math.min(h,mn(e,c));let r=(h-.008-o-t)/n,i=(o-.004)/n;return Math.max(.3,Math.min(r,i))}function ao(e,t=new Uint8Array(512*3*4)){let o=1e-6,a=1e-6;for(let s=0;s<512;s++)o=Math.max(o,e.head[s]*e.head[s],e.full[s]*e.full[s]),a=Math.max(a,e.body[s]);return[{values:e.head,range:o,power:2},{values:e.full,range:o,power:2},{values:e.body,range:a,power:1}].forEach(({values:s,range:h,power:r},i)=>{for(let c=0;c<512;c++){let l=Math.round(Math.min(Math.max(s[c]**r/h,0),1)*65535),f=(i*512+c)*4;t[f]=l>>8,t[f+1]=l&255,t[f+3]=255}}),{width:512,height:3,bytes:t,headRange:o,bodyRange:a}}var Bs,Zt,dn,Is,Os,Ds,U,un,N,Yi,ne,Qt,eo,ft,Ns,Jt,fn,Pe=R(()=>{Vt();dt();Bs=.03,Zt=.15,dn=38,Is=63,Os=.8,Ds=.004,U={deep:[.96,1.04],deepFrom:-.64,deepTo:.43,driftFrom:-.75,driftTo:.64},un=(e,t,o)=>{let a=Math.min(1,Math.max(0,(o-e)/(t-e)));return a*a*(3-2*a)},N=(e,t,o)=>e+(t-e)*o;Yi=ln.flatMap(e=>cn.filter(t=>ut(e,t)).map(t=>({head:e,body:t}))),ne={keeper:{head:"small",body:"mountain",sink:.045},visitor:{head:"capsule",body:"slight",sink:.03},sprout:{head:"big",body:"slight",sink:.035},sentinel:{head:"block",body:"square",sink:.01},lantern:{head:"pebble",body:"column",sink:.03},flame:{head:"drop",body:"taper",sink:.03},warden:{head:"dome",body:"square",sink:.03}},Qt=Object.keys(ne);eo=.775,ft=.19,Ns=.88,Jt=180,fn=(e,t)=>{let o=Math.min(1,Math.max(0,t))*(e.length-1),a=Math.min(e.length-2,Math.floor(o));return N(e[a],e[a+1],o-a)}});function bn(){return{blobs:Array.from({length:se},()=>({place:0,placeSpeed:0,aim:0,aimSpeed:0,length:0,lengthSpeed:0,root:0,tip:0}))}}function Mn(e,t,o){let a=e.pivot+(e.half-e.pivot)*o,n=e.pivot-(e.half+e.pivot)*o,s=ft*e.half;return{top:a,x:eo*e.wide*t,y:.5*(a-n)-s,middle:.5*(a+n),inset:s}}function mt(e,t,o){let a=to(e,o);return{x:Math.sin(o)*t.x*a,y:t.middle+Math.cos(o)*t.y*a}}function js(e,t,o){let a=Math.sign(o),n=Math.asin(Math.max(-.99,Math.min(.99,o/t.x)));if(to(e,n)>=1)return n;let s=0,h=Math.PI/2;for(let r=0;r<20;r++){let i=.5*(s+h);mt(e,t,i).x<Math.abs(o)?s=i:h=i}return a*.5*(s+h)}function Ks(e,t,o,a,n,s){let h=Math.max(1,Math.round(e.sproutCount)),r=Mn(o,a,n),i=kn(o),c=o.wide*a,f=2*Math.min(e.sproutSpread*c,.97*mt(o,r,Math.PI/2).x*h/Math.max(h-1,1))/h,m=t*e.sproutBeat,w=[];for(let p=0;p<h;p++){let d=p-.5*(h-1),u=d*f,g=js(o,r,u),b=mt(o,r,g).y,y=o.pivot+(wn(o,Math.abs(u)/a)-o.pivot)*n,M=.5+.5*Math.sin(m*.6-Math.abs(d)*.9),x=.5*M*M*M+.3*Math.sin(m*1.3+d*2.4)+.2*Math.sin(m*2.9+d*5.1),T=e.sproutTall*i*(1+x),L=y+Math.min(Math.max(r.top+T-y,0),Gs*T)*s,E=Math.max(L-b,0),oe=Math.min(e.sproutFat*i,.48*f)*Math.min(E/Math.max(L-y,.004),4);w.push({place:g,aim:-g+.1*Math.sin(m*.5+d*1.7),length:E,root:oe,tip:0})}return w}function Vs(e,t,o,a){let n=Math.max(1,Math.min(se,Math.round(e.sproutCount))),s=t*e.sproutBeat,h=kn(o),r=Math.pow(a,.75),i=[];for(let c=0;c<n;c++){let l=c-.5*(n-1),f=s*.33+l*.37+.6*Math.sin(s*.11+l),m=pt(no(Math.floor(f),l+9),no(Math.floor(f)+1,l+9),vn(0,.18,xn(f))),w=pt(Math.sin(s+l*2.1),2*m-1,e.sproutJolt),p=pt(.12*Math.sin(s*.5+l*1.9),.5*(no(Math.floor(f+.4),l+31)-.5),e.sproutJolt),d=e.sproutAt+l*e.sproutSpread,u=e.sproutAt+l*e.sproutSpread*1.25+p,g=Math.atan2(Math.sin(u)+.9*e.sproutDroop,Math.cos(u)-.7*e.sproutDroop),b=e.sproutTall*h*a*(.85+.25*Math.sin(l*4.1+1))*(1+pt(.1,.55,e.sproutJolt)*w)+ft*o.half;i.push({place:gn(d),aim:gn(g-d),length:b,root:e.sproutFat*h*r,tip:e.sproutBud*h*r})}return i}function Js(e,t,o,a,n,s){let h=(e.sproutUp>=.5?Ks(e,t,o,a,n,s):Vs(e,t,o,s)).sort((c,l)=>c.place-l.place),r=[],i=h.filter(c=>Math.abs(c.place)>Math.PI-.05);for(let c of i)r.push({...c,place:-Math.PI});for(let c of h)i.includes(c)||r.push(c);for(let c of i)r.push({...c,place:Math.PI});return Array.from({length:se},(c,l)=>r[Math.min(r.length-1,Math.floor((l+.5)/se*r.length))])}function so(e,t,o,a,n,s){let h=2*Math.PI*a,r=t+(h*h*(o-e)-2*n*h*t)*s;return[e+r*s,r]}function Sn(e,t,o,a,n,s,h,r,i){let c=vn($s,Xs,t.sprout)*Math.min(1,Math.max(0,h)),l=c>Us,f=l?Js(t,o,a,n,s,c):null,m=r?1:Math.max(1,Math.ceil(i*120)),w=i/m;e.blobs.forEach((p,d)=>{let u=f?f[d]:{place:p.place,aim:p.aim,length:0,root:p.root,tip:p.tip};if((r||p.length<.004&&p.lengthSpeed<=0&&l)&&(p.place=u.place,p.aim=u.aim,p.root=u.root,p.tip=u.tip,p.placeSpeed=p.aimSpeed=0,r)){p.length=u.length,p.lengthSpeed=0;return}let g=1+.22*Math.sin(d*2.4+1);for(let y=0;y<m;y++)[p.place,p.placeSpeed]=so(p.place,p.placeSpeed,u.place,Fe.place.hz*g,Fe.place.damping,w),[p.aim,p.aimSpeed]=so(p.aim,p.aimSpeed,u.aim,Fe.aim.hz*g,Fe.aim.damping,w),[p.length,p.lengthSpeed]=so(p.length,p.lengthSpeed,u.length,Fe.length.hz*g,Fe.length.damping,w),p.length<0&&(p.length=0,p.lengthSpeed=0);let b=Math.exp(-i*qs);p.root=u.root+(p.root-u.root)*b,p.tip=u.tip+(p.tip-u.tip)*b})}function An(e,t,o,a,n,s,h,r){let i=Mn(t,a,n),c=Math.cos(o[0]),l=-Math.sin(o[0]),f=Math.cos(o[1]),m=-Math.sin(o[1]),w=Math.cos(o[2]),p=Math.sin(o[2]),d=w*c,u=-w*l*m-p*f,g=p*c,b=-p*l*m+w*f,y=(T,L,E)=>{h[E]=T*d+(L-t.pivot)*g,h[E+1]=T*u+(L-t.pivot)*b+t.pivot},M=0,x=0;return e.blobs.forEach((T,L)=>{let E=T.length*s,{x:oe,y:A}=mt(t,i,T.place),F=T.place+T.aim-Math.max(-1.1,Math.min(1.1,Ys*T.placeSpeed));y(oe,A,L*4),y(oe+Math.sin(F)*E,A+Math.cos(F)*E,L*4+2);let $=Math.min(1,Math.abs(T.placeSpeed)/4),Se=Math.min(1,E/i.inset);r[L*2]=T.root*Se,r[L*2+1]=(T.tip+.012*$*Math.min(1,Math.max(0,E-i.inset)/.03))*Se,M=Math.max(M,$),x=Math.max(x,E)}),x>.002?M:-1}var se,Fe,qs,Ys,Gs,Us,$s,Xs,xn,no,vn,pt,gn,kn,io=R(()=>{j();Pe();se=13,Fe={place:{hz:1.25,damping:.42},aim:{hz:3.4,damping:.35},length:{hz:3.8,damping:.32}},qs=9,Ys=.13,Gs=3,Us=.01,$s=.2,Xs=.8;xn=e=>e-Math.floor(e),no=(e,t)=>xn(Math.sin(e*127.1+t*311.7)*43758.5453),vn=(e,t,o)=>{let a=Math.min(1,Math.max(0,(o-e)/(t-e)));return a*a*(3-2*a)},pt=(e,t,o)=>e+(t-e)*o,gn=e=>e-2*Math.PI*Math.round(e/(2*Math.PI));kn=e=>Math.sqrt(e.wide*e.half)/at});var _e,Tn,En,zn=R(()=>{Kt();tn();Pe();io();_e=e=>e.toFixed(5),Tn=`
attribute vec2 aPos;
void main() { gl_Position = vec4(aPos, 0.0, 1.0); }
`,En=`
precision highp float;
const int BLOBS = ${se};

uniform vec2 uRes;
uniform sampler2D uOutline;  // row 0: the head's half-widths squared, chin to crown. Row 1: the same head with its fullest jaw. Row 2: body half-widths, base to top
uniform vec2 uRange;     // what a stored 1 stands for: in the head's rows, in the body's row
uniform vec4 uHead;      // the head: widest half-width, half height, height of the point it turns about, depth as a share of width
uniform float uDrift;    // how far the head's slices drift back from jaw to crown, in units
uniform vec4 uEye;       // the right eye: its centre on the head, its half-width and half height. The left eye mirrors it
uniform float uPill;     // 0 oval eyes, 1 pills with round ends
uniform vec4 uBody;      // the body: heights of the top and base of its widths, half-width of the neck, widest half-width
uniform vec2 uBallEye;   // the eyes on the ball: how much smaller they are, and their height before that shrinking
uniform vec2 uShow;      // how strongly the fine spikes pale what they stand on: on the figure, on the ball
uniform float uUnit;     // pixels in one figure unit
uniform float uLift;     // head centre above the window centre, in units
uniform float uFace;     // 0 for the bust, 1 for the face alone
uniform vec3 uTurn;      // yaw, pitch, roll in radians
uniform vec2 uOpen;      // left and right eye, 0 dash to 1 open
uniform float uEyeSize;  // eye size as a share of the head's own
uniform vec4 uEyeForm;   // width and height as shares of the head's own eye, radians the outer corner is raised by, how much larger the right eye is
uniform vec4 uLids;      // upper lid: height and its rise towards the outer corner. Lower lid: depth and rise
uniform float uSag;      // how far the shoulders drop, in units
uniform float uFur;      // how tall the fine spikes on the head and body stand, in units
uniform vec4 uBlob[BLOBS];    // what grows out of the head: each one's root and tip, in units from the head's place on screen
uniform vec2 uBlobFat[BLOBS]; // each one's half-width at its root and at its tip
uniform vec2 uBlobs;          // 1 while any of them is out, and how softly neighbours run together, in units
uniform float uGlow;
uniform float uSoft;
uniform float uBreath;   // -1 to 1
uniform vec2 uGaze;      // how far the eyes have slid across the face, in units
uniform float uSway;     // sideways shift of the shoulders, in units
uniform float uZoom;     // 1 at rest, larger when it leans in
uniform vec2 uWide;      // how much wider than at rest: head, shoulders
uniform float uTall;     // how much taller than at rest the head is
uniform float uChin;     // 0 the head's own jaw, 1 its fullest
uniform vec2 uReach;     // how far the head pushes out towards what it looks at, in units

// Set once a pixel in main(): how full the jaw is. It is uChin at rest and fullest as the head becomes the ball.
float gChin;

uniform float uClock;    // seconds

${Ja}
${en}

mat3 turnMatrix(vec3 turn) {
  float cy = cos(turn.x), sy = -sin(turn.x);
  float cp = cos(turn.y), sp = -sin(turn.y);
  float cr = cos(turn.z), sr = sin(turn.z);
  mat3 yaw = mat3(cy, 0.0, -sy, 0.0, 1.0, 0.0, sy, 0.0, cy);
  mat3 pitch = mat3(1.0, 0.0, 0.0, 0.0, cp, -sp, 0.0, sp, cp);
  mat3 roll = mat3(cr, sr, 0.0, -sr, cr, 0.0, 0.0, 0.0, 1.0);
  return roll * yaw * pitch;
}

// A 16-bit value read from two channels of one row, as a share of that row's
// range. Reading between samples still gives the right value, because the
// decoding is a plain weighted sum. v picks the row.
float tableAt(float along, float v) {
  float u = mix(0.5, ${511}.5, clamp(along, 0.0, 1.0)) / ${512}.0;
  vec4 texel = texture2D(uOutline, vec2(u, v));
  return (texel.r * 65280.0 + texel.g * 255.0) / 65535.0;
}

// The head's rows hold widths squared. Near the crown and the chin the width
// goes as a square root, so its square runs straight between samples and the
// ends come out round instead of pointed. Rows 0 and 1 are the head's own jaw
// and its fullest. A feeling fills the jaw out by reading between the two
// rows, which blends them.
float headWidth(float y) {
  return sqrt(tableAt((y + uHead.y) / (2.0 * uHead.y), (0.5 + gChin) / 3.0) * uRange.x);
}

// The shoulders widen from the neck out, so the neck keeps its own width.
// Above the top of its widths the body carries on at the width of its neck.
float bodyWidth(float y) {
  float own = tableAt((y - uBody.y) / (uBody.x - uBody.y), 5.0 / 6.0) * uRange.y;
  return uBody.z + (own - uBody.z) * uWide.y;
}

// How deep each level slice is for its width, and where its middle sits front
// to back. The slices are a little deeper towards the crown.
vec2 depthAt(float y) {
  float share = y / uHead.y;
  return vec2(
    uHead.w * mix(${_e(U.deep[0])}, ${_e(U.deep[1])}, smoothstep(${_e(U.deepFrom)}, ${_e(U.deepTo)}, share)),
    uDrift * mix(1.0, -1.0, smoothstep(${_e(U.driftFrom)}, ${_e(U.driftTo)}, share)));
}

// How fast the width squared changes with height. The width itself turns
// straight down at the crown and the chin, where its slope has no limit. Its
// square stays smooth there, so the distance and the facing are built on it.
float headSquareSlope(float y) {
  float reach = 0.032 * uHead.y;
  float low = max(y - reach, -uHead.y);
  float high = min(y + reach, uHead.y);
  float a = headWidth(low);
  float b = headWidth(high);
  return (b * b - a * a) / (high - low);
}

// A taller head is the resting head stretched up and down from the point it
// turns about, so it stays seated on the neck. This maps a point on the
// stretched head back to the resting one.
vec3 unstretch(vec3 p) {
  return vec3(p.x, uHead.z + (p.y - uHead.z) / uTall, p.z);
}

// The head seen from the front is exactly its outline. Each level slice is an
// oval of the outline's width.
float headDistance(vec3 p) {
  p = unstretch(p);
  float y = clamp(p.y, -uHead.y, uHead.y);
  float w = headWidth(y);
  float lean = headSquareSlope(y);
  vec2 depth = depthAt(y);
  // Widening stretches each slice sideways only. Its depth stays as it was.
  float r = length(vec2(p.x / uWide.x, (p.z - depth.y) / depth.x));
  float d = (r * r - w * w) / max(sqrt(4.0 * r * r + lean * lean), 1e-4) * min(min(depth.x, uWide.x), min(uTall, 1.0));
  float past = abs(p.y) - uHead.y;
  return past > 0.0 ? length(vec2(max(d, 0.0), past)) : d;
}

// Which way the surface faces, worked out from the slice's oval and the slope
// of the width. Differencing headDistance would difference that slope a second
// time and every bump in a drawn outline would show in the shading.
vec3 headNormal(vec3 p) {
  p = unstretch(p);
  float y = clamp(p.y, -uHead.y, uHead.y);
  vec2 depth = depthAt(y);
  vec2 q = vec2(p.x / uWide.x, (p.z - depth.y) / depth.x);
  float reach = 0.054 * uHead.y;
  vec2 above = depthAt(y + reach);
  vec2 below = depthAt(y - reach);
  float drift = ((p.z - above.y) / above.x - (p.z - below.y) / below.x) / (2.0 * reach);
  return normalize(vec3(2.0 * q.x / uWide.x, (2.0 * q.y * drift - headSquareSlope(y)) / uTall, 2.0 * q.y / depth.x));
}

// Set once a pixel in main(): a bulge that travels up through the head as the
// body arrives in it, and the height it has reached.
float gSwell;
float gSwellAt;

// What grows out of the head. Each is a tapered stroke from a root inside the
// head to a tip, drawn flat behind the head and measured once a pixel.
// sprouts.ts moves them. Returns the distance to the nearest in units, and how
// far along it the pixel is from root to tip.
vec2 sproutDistance(vec2 q, vec2 centre, vec2 frame) {
  float d = 1.0;
  float along = 0.0;
  float k = uBlobs.y;
  for (int i = 0; i < BLOBS; i++) {
    vec2 pa = q - uBlob[i].xy;
    vec2 ba = uBlob[i].zw - uBlob[i].xy;
    // When a spring overshoots, ease the tip into the last tenth of the portrait.
    if (uFace > 0.5) {
      vec2 tip = uBlob[i].zw + centre;
      vec2 past = max(abs(tip) + uBlobFat[i].y - 0.9 * frame, vec2(0.0));
      ba -= sign(tip) * past * past / (past + 0.05 * frame);
    }
    float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-7), 0.0, 1.0);
    float one = length(pa - ba * h) - mix(uBlobFat[i].x, uBlobFat[i].y, h);
    // Neighbours run together like drops.
    float w = clamp(0.5 + 0.5 * (d - one) / k, 0.0, 1.0);
    along = mix(along, h, w);
    d = mix(d, one, w) - k * w * (1.0 - w);
  }
  return vec2(d, along);
}

// The head on its way to becoming the ball. Each is measured in its own frame and the two are blended.
float figureDistance(vec3 local) {
  float d = gShape <= 0.0 ? headDistance(local)
    : gShape >= 1.0 ? ballDistance(gSpin * local)
    : mix(headDistance(local), ballDistance(gSpin * local), gShape);
  if (gSwell <= 0.0) return d;
  float off = (local.y - gSwellAt) / (0.48 * uHead.y);
  return d - gSwell * exp(-off * off);
}

float roundBox(vec2 p, vec2 half_, float radius) {
  vec2 q = abs(p) - half_ + radius;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
}

// The neck and shoulders, from the body's widths. The neck carries on up
// behind the head, so no gap opens under the jaw.
// The neck ends in a round cap centred at the height given, the point the head
// turns about. That point is deep inside the head, further from its surface
// than the cap is wide, so the head covers the neck's end at every turn.
float bodyDistance(vec2 p, float top) {
  float past = p.y - top;
  if (past > 0.0) return length(vec2(p.x, past)) - bodyWidth(top);
  float w = bodyWidth(p.y);
  float slope = (bodyWidth(p.y + 0.004) - bodyWidth(p.y - 0.004)) / 0.008;
  return (abs(p.x) - w) / sqrt(1.0 + slope * slope);
}

// Where a point of the figure is for the waves: the whole figure bent round as
// if it were part of a ball, so one wave runs through the body and the head.
vec3 waveAt(vec2 fig) {
  return normalize(vec3(fig.x * 1.7, (fig.y - uBody.x + 0.05) * 2.3, 0.5));
}

// One eye. Returns the solid core in x and the glow round it in y.
// side is -1 for the left eye and 1 for the right. An open eye is the head's
// own eye, an oval or a pill, turned about its middle and cut flat by
// a lid above and a lid below when the feeling brings them in. A shut one is a
// level dash.
vec2 eye(vec2 at, float side, float open, float aa) {
  // With an uneven pair the right eye grows and the left shrinks a little.
  vec2 own = uEye.zw * uEyeSize * (1.0 + uEyeForm.w * (side > 0.0 ? 1.0 : -0.4));
  // One length for the eye's size whatever its shape.
  float mean = sqrt(own.x * own.y);
  float lean = -side * uEyeForm.z * open;
  float c = cos(lean), s = sin(lean);
  at = mat2(c, s, -s, c) * at;
  vec2 half_ = vec2(mix(max(own.x, 1.2 * mean), own.x * uEyeForm.x, open), mix(0.16 * mean, own.y * uEyeForm.y, open));
  float box = roundBox(at, half_, min(half_.x, half_.y));
  float oval = (length(at / half_) - 1.0) * min(half_.x, half_.y);
  float awake = smoothstep(0.2, 0.8, open);
  float d = mix(box, mix(oval, box, uPill), awake);
  // The lids, measured on the eye's own size. out_ runs from -1 at the inner corner to 1 at the outer.
  float out_ = side * at.x / own.x;
  float rise = own.y / 1.22;
  float upper = at.y - rise * (mix(2.0, uLids.x, awake) + uLids.y * out_);
  float lower = rise * (uLids.w * out_ - mix(2.0, uLids.z, awake)) - at.y;
  float blend = 0.25 * min(own.x, rise);
  d = smax(smax(d, upper, blend), lower, blend);
  return vec2(1.0 - smoothstep(-aa, aa, d), exp(-max(d, 0.0) / (0.6 * mean)));
}

vec4 bodyLayer(vec2 p, vec3 headAt, vec3 pivot, float soft, float needles, float px) {
  if (uFace > 0.5) return vec4(0.0);
  float top = uBody.x;
  float rise = smoothstep(0.0, 0.62, uBall);
  // The flat body. The neck bends from the shoulders to the point the head
  // turns about, which moves as the head pushes out towards what it looks at.
  vec2 bp = p;
  bp.x -= uSway * smoothstep(top - 0.58, top - 0.13, p.y);
  vec2 nape = pivot.xy + headAt.xy;
  float bend = top - 0.19;
  float up = clamp((p.y - bend) / (nape.y - bend), 0.0, 1.0);
  bp.x -= (nape.x - uSway) * up * up * (3.0 - 2.0 * up);
  bp.y -= uBreath * 0.004 * smoothstep(top - 0.03, top - 0.33, p.y);
  // The shoulders drop or hunch, from just inside the neck's width out to the body's widest. The neck stays where it is.
  bp.y += uSag * smoothstep(0.7 * uBody.z, max(0.85 * uBody.w, uBody.z + 0.05), abs(bp.x));
  // The body's top stays below the point the head turns about. A head that sinks further pushes the body down with it, so the neck's cap never takes a shoulder's width.
  bp.y += max(top - nape.y, 0.0);
  float capY = max(nape.y, top);
  float bd = bodyDistance(bp, capY);
  // Where the body's colour is read. It runs upwards as the body does.
  vec2 cp = bp;
  // How far the rim that gathers the body starts from the head: past the bottom of the bust.
  float reach0 = 0.57 - top;
  if (rise > 0.0) {
    // What is left of the body lies inside a rim that closes in on the head
    // from below, so the base lifts first. The rim wobbles as it comes.
    vec2 off = p - headAt.xy;
    float away = length(off);
    float round_ = atan(off.x, -off.y);
    float reach = mix(reach0, 0.0, rise);
    float rim = reach * (1.0 + smoothstep(0.0, 0.2, rise) * (0.07 * sin(3.0 * round_ + 9.0 * uBall) + 0.04 * sin(5.0 * round_ - 14.0 * uBall + 1.0)));
    // The shoulders draw in towards the neck as the body runs up it.
    float slim = mix(1.0, 0.5, smoothstep(0.15, 0.9, rise));
    cp = vec2(bp.x / slim, bp.y - 0.3 * rise);
    bd = bodyDistance(vec2(bp.x / slim, bp.y), capY) * slim;
    // Joined softly, so there is no corner where the rim meets the sides.
    bd = smax(bd, away - rim, 0.07);
    // A bead hangs where the rim is lowest and rides up with it.
    float fat = 0.08 * sin(3.1416 * smoothstep(0.1, 1.0, rise));
    if (fat > 0.0) bd = smin(bd, length(off - vec2(0.04 * sin(7.0 * uBall), fat - reach)) - fat, 0.06);
  }
  // The soft edge lies inside the outline, so the figure fades out by the line.
  float bodyAlpha = 1.0 - smoothstep(-soft, soft * 0.25, bd);
  // The bust fades out at the bottom. The fade goes as the rim comes up through it, and the rim is its bottom edge from then on.
  float fade = smoothstep(top - 0.45, top - 0.23, p.y);
  bodyAlpha *= mix(fade, 1.0, 1.0 - smoothstep(reach0 - 0.32, reach0 - 0.08, mix(reach0, 0.0, rise))) * (1.0 - smoothstep(0.85, 1.0, rise));
  // The body's colours are pushed along the way the feeling flows and round its middle.
  {
    vec2 middle = vec2(0.0, top - 0.23);
    float twist = uFlow.z * 0.5 * sin(uFlowed.z * 1.7 - 5.0 * length(cp - middle));
    cp += 0.07 * vec2(
      uFlow.x * sin(7.0 * cp.x - 3.0 * uFlowed.x + 3.0 * cp.y) - twist * (cp.y - middle.y),
      uFlow.y * sin(7.0 * cp.y - 3.0 * uFlowed.y + 3.0 * cp.x) + twist * cp.x);
  }
  vec3 bodyColor = bodyColour(cp);
  // The ball's fine spikes, on the body too. The body is flat, so they are
  // drawn flat: a lattice of pale dots across it, and spikes along its outline
  // that stand out square to it. The same waves lift them.
  float fur = uFur * (1.0 - smoothstep(0.0, 0.25, rise));
  if (fur > 0.0 && bd < fur + 2.0 * px) {
    float pitch = uSpike.x * uBallR;
    vec3 round_ = waveAt(p);
    if (needles > 0.0 && bd > -min(soft, 0.0025)) {
      const float e = 0.003;
      vec2 out_ = normalize(vec2(
        bodyDistance(bp + vec2(e, 0.0), capY) - bodyDistance(bp - vec2(e, 0.0), capY),
        bodyDistance(bp + vec2(0.0, e), capY) - bodyDistance(bp - vec2(0.0, e), capY)) + 1e-6);
      float along = dot(bp, vec2(-out_.y, out_.x)) / pitch;
      float nearest_ = floor(along + 0.5);
      float tall = fur * furLift(round_, hash2(vec2(nearest_, floor(bp.y * 9.0) + 40.0)));
      float gap = spikeGap(abs(along - nearest_) * pitch, max(bd, 0.0), tall);
      // A spike only a pixel or two tall reads as a rough edge, so it is left out until it is tall enough to read as a point.
      float spike = needles * (1.0 - smoothstep(0.0, 1.2 * px, gap)) * fade * smoothstep(2.0 * px, 5.0 * px, tall);
      bodyColor = mix(bodyColor, vec3(1.0), 0.6 * spike * clamp(bd / max(fur, 1e-4), 0.0, 1.0));
      bodyAlpha = max(bodyAlpha, spike);
    }
    if (bd < 0.0) {
      vec2 q = bp / pitch;
      float row = floor(q.y / 0.866 + 0.5);
      q.x -= 0.5 * mod(row, 2.0);
      vec2 middle = vec2(floor(q.x + 0.5), row);
      float off = length(vec2(q.x - middle.x, q.y - row * 0.866)) / (0.5 * SPIKE_FILL);
      float lift = furLift(round_, hash2(middle + 23.0));
      bodyColor = mix(bodyColor, vec3(1.0), 0.6 * uShow.x * (fur / max(uFur, 1e-4)) * lift * max(1.0 - off, 0.0) * smoothstep(0.0, -2.0 * pitch, bd));
    }
  }
  return vec4(bodyColor * bodyAlpha, bodyAlpha);
}

void main() {
  vec2 p = (gl_FragCoord.xy - 0.5 * uRes) / uUnit - vec2(0.0, uLift);
  // A close portrait leans in about its centre. The bust leans in about the neck.
  vec2 root = uFace > 0.5 ? vec2(0.0) : vec2(0.0, uBody.x - 0.13);
  float zoom = uFace > 0.5 ? mix(1.0, uZoom, 0.25) : uZoom;
  p = (p - root) / zoom + root;
  float px = 1.0 / (uUnit * zoom);
  // The fade grows faster than the setting, so its top end is a wide haze. At 0.5 it is 0.0025 units.
  float soft = 0.0025 * pow(2.0 * uSoft, 1.5);
  // The fine spikes along the outline are hard-edged. They thin away as the edge is made softer, or they would fill the fade in.
  float needles = 1.0 - smoothstep(0.0025, 0.012, soft);
  // How far past 0.5 the edge has been softened, 0 to 1.
  float hazy = smoothstep(0.0025, 0.037, soft);

  mat3 turn = turnMatrix(uTurn);
  // Gathering into the ball. The base of the body lifts first and the body
  // runs up into the head. The head swells as it arrives, then rounds off into
  // the ball where it is. The spikes come out last.
  // The jaw fills out once the body has gone in, so the blend into the ball has no point at the bottom.
  gChin = clamp(mix(uChin, 1.0, smoothstep(0.56, 0.76, uBall)), 0.0, 1.0);
  gShape = smoothstep(0.48, 0.9, uBall);
  gSpin = spinMatrix(uSpin);
  gGrow = smoothstep(0.9, 1.0, uBall);
  // Only the bust has a body to gather into the head.
  gSwell = uFace > 0.5 ? 0.0 : 0.23 * uHead.x * smoothstep(0.36, 0.56, uBall) * (1.0 - smoothstep(0.6, 0.88, uBall));
  gSwellAt = uHead.y * mix(-1.07, 0.75, smoothstep(0.36, 0.8, uBall));
  // The eyes shrink to fit the ball's face and sit near its middle.
  float eyeScale = mix(1.0, uBallEye.x, gShape);
  float eyeY = mix(uHead.z + (uEye.y - uHead.z) * uTall, uBallEye.y, gShape);
  vec2 eyeLeft = uGaze + vec2(-uEye.x * uWide.x, eyeY);
  vec2 eyeRight = uGaze + vec2(uEye.x * uWide.x, eyeY);
  gEyeLeft = eyeLeft * eyeScale;
  gEyeRight = eyeRight * eyeScale;
  gEyeClear = (1.1 * max(uEye.z * uEyeForm.x, uEye.w * uEyeForm.y) * uEyeSize + 0.012) * eyeScale;
  vec3 headAt = mix(vec3(uSway + uReach.x, uReach.y, 0.0), vec3(BALL_AT, 0.0), smoothstep(0.0, 0.9, uBall));
  // The ball bobs with its jiggle.
  headAt.y += 0.022 * uWobble * gShape;
  // The head turns about a point low in the skull. The ball turns about its own middle.
  vec3 pivot = vec3(0.0, uHead.z, 0.0) * (1.0 - gShape);

  // In a portrait the camera follows the middle of the turning head.
  if (uFace > 0.5) headAt.xy = (pivot * turn - pivot).xy;
  vec4 body = bodyLayer(p, headAt, pivot, soft, needles, px);
  vec3 paint = body.rgb;
  float bodyAlpha = body.a;
  float alpha = bodyAlpha;

  // The head.
  // Each step is at least STRIDE long, so a ray that skims the head still gets
  // past it within the loop and its closest pass is measured, which is what
  // draws the soft edge.
  const float START = 0.38;
  const float STRIDE = 0.008;
  // The solid head stops this far inside its outline and fades out by the line.
  float EDGE = min(soft * 0.6, 0.004);
  vec3 ro = vec3(p - headAt.xy, START);
  float t = 0.0;
  float nearest = 1.0;
  bool hit = false;
  vec3 local = vec3(0.0);
  vec3 closest = vec3(0.0);
  float headAlpha = 0.0;
  // How much of its own light a spike gives off at this pixel, 0 to 1.
  float lifted = 0.0;
  // How far the pixel is from what grows out of the head, and how far along it.
  vec2 sprout = vec2(1.0, 0.0);
  // The head's size on screen, as one length.
  float headR = sqrt(uHead.x * uHead.y);
  // Nothing of the head reaches a pixel this far from it, so the walk is skipped there.
  float headReach = 1.2 * length(vec2(uHead.x * max(uWide.x, 1.04 * uHead.w), uHead.y * max(uTall, 1.0))) + 0.4 * abs(uHead.z) + uFur + 0.04;
  bool nearHead = dot(ro.xy, ro.xy) < headReach * headReach;
  // What grows out of the head can reach further than the head's own walk is run for.
  if (uBlobs.x > 0.0 && dot(ro.xy, ro.xy) < (headReach + 0.3) * (headReach + 0.3)) {
    sprout = sproutDistance(ro.xy, headAt.xy + vec2(0.0, uLift / zoom), 0.5 * uRes * px);
  }
  if (gShape >= 1.0) {
    // The finished ball, spikes and all.
    vec3 foot;
    vec3 found = ballWalk(gSpin * (turn * ro), gSpin * (turn * vec3(0.0, 0.0, -1.0)), max(EDGE, 1.2 * px), foot);
    headAlpha = found.x;
    hit = found.x >= 1.0;
    // A risen spike glows along its whole length, most at its point.
    lifted = uShow.y * (0.3 * found.z + 0.7 * found.y);
    // Its colour is that of the ball under it, so a spike is made of the same stuff.
    local = foot * gSpin;
  } else if (nearHead) {
    for (int i = 0; i < 160; i++) {
      local = turn * (ro - vec3(0.0, 0.0, t) - pivot) + pivot;
      float d = figureDistance(local) + EDGE;
      if (d < nearest) { nearest = d; closest = local; }
      if (d < 0.0004) { hit = true; break; }
      t += max(d * 0.6, STRIDE);
      if (t > 2.0 * START) break;
    }
    // A long step can land inside the head. Walk back out to the surface.
    if (hit) {
      for (int i = 0; i < 3; i++) {
        t += figureDistance(local) + EDGE;
        local = turn * (ro - vec3(0.0, 0.0, t) - pivot) + pivot;
      }
    }
    // A ray that misses takes its colour from where it passed closest to the head.
    if (!hit) local = closest;
    headAlpha = hit ? 1.0 : 1.0 - smoothstep(0.0, EDGE, nearest);
    // The fine spikes on the head. Seen end on they are pale dots. Past the
    // outline they stand out from the point the ray passed closest to.
    float fur = uFur * (1.0 - smoothstep(0.0, 0.25, uBall));
    if (fur > 0.0 && (hit || nearest < fur + EDGE + 2.0 * px)) {
      vec3 dir = normalize(unstretch(local) + 1e-5);
      vec4 near = spikeNear(dir);
      float across = length(dir - near.xyz) / (0.5 * SPIKE_FILL * uSpike.x);
      vec3 where = waveAt(p);
      float lift = furLift(where, near.w);
      // None over the eyes.
      lift *= hit ? smoothstep(1.0, 1.7, min(length(local.xy - eyeLeft), length(local.xy - eyeRight)) / gEyeClear) : 1.0;
      if (hit) {
        lifted = uShow.x * (fur / max(uFur, 1e-4)) * lift * max(1.0 - across, 0.0);
      } else {
        // Along the outline the spikes are counted round the head's middle, so each one is a clean needle pointing outwards.
        float pitch = uSpike.x * uBallR;
        float round_ = atan(ro.x, ro.y) * headR / pitch;
        float one = floor(round_ + 0.5);
        float above = max(nearest - EDGE, 0.0);
        float tall = fur * furLift(where, hash2(vec2(one, 77.0)));
        float gap = spikeGap(abs(round_ - one) * pitch * length(ro.xy) / headR, above, tall);
        // None where the neck is behind, and none round a sprout.
        float spike = needles * (1.0 - smoothstep(0.0, 1.2 * px, gap)) * (1.0 - bodyAlpha) * smoothstep(2.0 * px, 5.0 * px, tall);
        spike *= smoothstep(0.0, 0.008, sprout.x);
        if (spike > headAlpha) {
          headAlpha = spike;
          lifted = clamp(above / fur, 0.0, 1.0);
        }
      }
    }
  }
  // What grows out of the head lies behind it and over the body. It runs softly into the head's outline.
  float joined = hit ? sprout.x : smin(sprout.x, nearest - EDGE, uBlobs.y + 0.004);
  float edge = max(EDGE, 1.2 * px);
  float sproutAlpha = uBlobs.x * (1.0 - smoothstep(-edge, 0.0, joined));
  // The head's half sizes, for placing colour.
  vec3 headHalf = vec3(uHead.x, uHead.y, 1.16 * uHead.x);
  if (sproutAlpha > 0.0) {
    // One flat tone of the head's colour where it stands, paler towards its tip.
    vec3 at = turn * (vec3(ro.xy, 0.0) - pivot) + pivot;
    vec3 tone = mix(headColour(unstretch(at) / headHalf, 0.0), vec3(1.0), 0.25 * sprout.y);
    paint = tone * sproutAlpha + paint * (1.0 - sproutAlpha);
    alpha = sproutAlpha + alpha * (1.0 - sproutAlpha);
  }
  if (headAlpha > 0.0) {
    // The ball's own frame, which spins. Its colours and eyes ride on it.
    vec3 spun = gSpin * local;
    vec3 share = mix(unstretch(local), spun, gShape) / headHalf;
    // The smooth facing sets the rim and the colour. The bumps are lit separately.
    vec3 normal = normalize(mix(headNormal(local), normalize(local + 1e-5), gShape));
    float facing = clamp((normal * turn).z, 0.0, 1.0);
    float rim = hit ? 1.0 - facing : 1.0;
    // The head hides the body behind it completely, even where its own edge pales.
    float cover = headAlpha;

    // Near a sprout the head keeps its full colour, so the two read as one piece.
    float rooted = uBlobs.x * (1.0 - smoothstep(0.0, 0.03, sprout.x));
    vec3 headColor = headColour(share, rim * (1.0 - rooted));
    // The crown pales towards its outline.
    headAlpha *= 1.0 - 0.45 * (1.0 - rooted) * rim * rim * smoothstep(-0.5, 0.5, share.y);
    // A softer edge fades the whole head out towards its outline, and lets what is behind show through the fade.
    headAlpha *= 1.0 - hazy * (1.0 - rooted) * pow(rim, mix(4.0, 1.3, hazy));
    cover = mix(cover, headAlpha, hazy);

    // No lamp falls on the ball. A spike gives off more of its own light the higher it stands.
    headColor = mix(headColor, vec3(1.0), 0.6 * lifted);
    if (hit && (gSpin * normal).z > 0.0) {
      float aa = 1.5 * px / eyeScale;
      vec2 left = eye(spun.xy / eyeScale - eyeLeft, -1.0, uOpen.x, aa);
      vec2 right = eye(spun.xy / eyeScale - eyeRight, 1.0, uOpen.y, aa);
      float glow = max(left.y, right.y) * uGlow * facing;
      float core = max(left.x, right.x);
      headColor = mix(headColor, vec3(1.0), clamp(glow * 0.75, 0.0, 1.0));
      headColor = mix(headColor, vec3(1.0), core);
      headAlpha = max(headAlpha, core);
    }
    paint = headColor * headAlpha + paint * (1.0 - cover);
    alpha = headAlpha + alpha * (1.0 - cover);
  }

  gl_FragColor = vec4(paint, alpha);
}
`});function Ln(e,t,o){let a=e.createShader(t);if(!a)throw new Error("Could not create shader");if(e.shaderSource(a,o),e.compileShader(a),!e.getShaderParameter(a,e.COMPILE_STATUS))throw new Error(e.getShaderInfoLog(a)??"Shader compile failed");return a}function Rn(e){let t=e.createProgram();if(!t)throw new Error("Could not create program");if(e.attachShader(t,Ln(e,e.VERTEX_SHADER,Tn)),e.attachShader(t,Ln(e,e.FRAGMENT_SHADER,En)),e.linkProgram(t),!e.getProgramParameter(t,e.LINK_STATUS))throw new Error(e.getProgramInfoLog(t)??"Program link failed");e.useProgram(t);let o=e.createBuffer();e.bindBuffer(e.ARRAY_BUFFER,o),e.bufferData(e.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),e.STATIC_DRAW);let a=e.getAttribLocation(t,"aPos");e.enableVertexAttribArray(a),e.vertexAttribPointer(a,2,e.FLOAT,!1,0,0);let n=new Map,s=r=>(n.has(r)||n.set(r,e.getUniformLocation(t,r)),n.get(r)??null),h=new Map;return{set(r,i,c,l,f){let m=s(r);c===void 0?e.uniform1f(m,i):l===void 0?e.uniform2f(m,i,c):f===void 0?e.uniform3f(m,i,c,l):e.uniform4f(m,i,c,l,f)},table(r,i,c,l,f){e.activeTexture(e.TEXTURE0+i),h.has(i)||(h.set(i,e.createTexture()),e.bindTexture(e.TEXTURE_2D,h.get(i)??null),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_S,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_T,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MIN_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MAG_FILTER,e.LINEAR),e.uniform1i(s(r),i)),e.bindTexture(e.TEXTURE_2D,h.get(i)??null),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,c,l,0,e.RGBA,e.UNSIGNED_BYTE,f)},setList(r,i,c){let l=s(r);i===2?e.uniform2fv(l,c):i===3?e.uniform3fv(l,c):e.uniform4fv(l,c)}}}var Pn=R(()=>{zn()});function ti(e){let t={},o=q.find(n=>Fn(e,Ge[n])<Qs),a=0;for(let n of q)t[n]=o?n===o?1:0:1/Math.pow(Fn(e,Ge[n]),Zs),a+=t[n];for(let n of q)t[n]/=a;return t}function lo(e,t){if(!t)return e;let o={...e};for(let a of q)t[a]&&(o[a]={...e[a],...t[a]});return o}function wt(e,t,o=he){let a=ti(e),n=o[q[0]];for(let r of Object.keys(n)){let i=n[r];if(typeof i=="number"){let c=0;for(let l of q)c+=a[l]*o[l][r];t[r]=c}else{let c=t[r];for(let l=0;l<i.length;l++){let f=0;for(let m of q)f+=a[m]*o[m][r][l];c[l]=f}}}let s=0,h=null;for(let r of q){let i=a[r]*o[r].sprout;i>s&&(s=i,h=o[r])}if(h)for(let r of oi)t[r]=h[r];return t}function Ue(e){if(typeof e!="string")return ei(e);let t=Ge[e];if(!t)throw new Error(`visi: no feeling named "${e}"`);return{...t}}var Ge,Zs,Qs,Fn,ro,ei,oi,ho=R(()=>{ce();Ge={calm:{pleasure:.7,arousal:-1,dominance:.4},warm:{pleasure:.5,arousal:0,dominance:.25},curious:{pleasure:1,arousal:1,dominance:-1},unsure:{pleasure:-.25,arousal:.25,dominance:-.5},delighted:{pleasure:1,arousal:1,dominance:1},startled:{pleasure:-1,arousal:1,dominance:-1},angry:{pleasure:-1,arousal:1,dominance:1},deflated:{pleasure:-1,arousal:-1,dominance:-1},docile:{pleasure:1,arousal:-1,dominance:-1},disdainful:{pleasure:-1,arousal:-1,dominance:1},neutral:{pleasure:0,arousal:0,dominance:0}},Zs=4,Qs=1e-4,Fn=(e,t)=>Math.hypot(e.pleasure-t.pleasure,e.arousal-t.arousal,e.dominance-t.dominance),ro=e=>Math.min(1,Math.max(-1,e)),ei=e=>({pleasure:ro(e.pleasure),arousal:ro(e.arousal),dominance:ro(e.dominance)});oi=["sproutAt","sproutSpread","sproutTall","sproutFat","sproutBud","sproutBeat","sproutDroop","sproutCount","sproutUp","sproutJolt"]});function uo({width:e,height:t}){return Math.min(t*Rt.height,e*Rt.width)}function Bn(e,t){return{x:e.width/2,y:e.height/2-t*uo(e)}}function In(e,t,o){if(!e)return null;let a=Bn(t,o),n=Math.max(1,t.width,t.height)/2;return{x:ie((e.x-a.x)/n,-1,1),y:ie((a.y-e.y)/n,-1,1)}}function On(e,t,o){let a=Bn(t,o),n=e.x-a.x,s=a.y-e.y,h=Math.max(t.width/2,t.height/2,Math.abs(n),Math.abs(s),1);return{x:n/h,y:s/h}}function ke(e,t,o,a){return t+(e-t)*Math.exp(-o*a)}function _n(e,t,o,{hz:a,damping:n},s,h){let r=2*Math.PI*a*s,i=t+(r*r*(o-e)-2*n*r*t)*h;return[e+i*h,i]}function co(e,t,o,a,n,s){[e.x,t.x]=_n(e.x,t.x,o.x,a,n,s),[e.y,t.y]=_n(e.y,t.y,o.y,a,n,s)}function fo(){return{seen:null,drift:{x:0,y:0},interest:0,focus:{x:0,y:0},head:{x:0,y:0},headSpeed:{x:0,y:0},gaze:{x:0,y:0},gazeSpeed:{x:0,y:0},body:{x:0,y:0},bodySpeed:{x:0,y:0},tilt:0,openLeft:1,openRight:1}}function ni(e,t,o,a,n,s,h){let r=t&&e.seen?{x:(t.x-e.seen.x)/s,y:(t.y-e.seen.y)/s}:{x:0,y:0};e.drift.x=ke(e.drift.x,r.x,s,18),e.drift.y=ke(e.drift.y,r.y,s,18),e.seen=t?{...t}:null;let i=Math.min(Math.hypot(e.drift.x,e.drift.y),3),c=t||h?o.rest:0;e.interest+=(o.notice*i*(1-e.interest)-o.bore*(e.interest-c))*s,e.interest=ie(e.interest,0,1);let l=ie(e.interest/.3,0,1),f=h??(t?{x:(t.x+e.drift.x*o.lead)*l,y:(t.y+e.drift.y*o.lead)*l}:{x:0,y:0}),m=o.focusRate*n*(h?2:.2+e.interest);e.focus.x=ke(e.focus.x,ie(f.x,-1.2,1.2),s,m),e.focus.y=ke(e.focus.y,ie(f.y,-1.2,1.2),s,m),co(e.head,e.headSpeed,{x:e.focus.x*o.head.gain,y:e.focus.y*o.head.gain},o.head,n,s),co(e.body,e.bodySpeed,{x:e.focus.x*o.body.gain,y:e.focus.y*o.body.gain},o.body,n,s);let w={x:ie((e.focus.x-e.head.x)*2.2,-1,1),y:ie((e.focus.y-e.head.y)*2.2,-1,1)};co(e.gaze,e.gazeSpeed,w,o.eyes,n,s),e.tilt=ke(e.tilt,o.tilt*e.interest*ie(e.focus.x*3,-1,1),s,3*n),e.openLeft=ke(e.openLeft,a[0],s,a[0]<e.openLeft?Ce.shut:Ce.open),e.openRight=ke(e.openRight,a[1],s,a[1]<e.openRight?Ce.shut:Ce.open)}function Dn(e,t,o,a,n,s,h=null){if(s<=0)return;let r=Math.max(1,Math.ceil(s/ai));for(let i=0;i<r;i++)ni(e,h?null:t,o,a,n,s/r,h)}function yt(e,t,o=Math.random){return{next:e+t[0]+o()*(t[1]-t[0]),until:0}}function Hn(e,t,o){e.until=t+Pt,e.next=Math.max(e.next,t+o[0])}function Cn(e,t,o,a=Math.random){return e.next-t>o[1]&&(e.next=yt(t,o,a).next),t>=e.next&&(e.until=t+Pt,e.next=yt(t,o,a).next),t<e.until}var ie,ai,Nn=R(()=>{j();ie=(e,t,o)=>Math.min(o,Math.max(t,e)),ai=1/120});function Wn(e,t){if(typeof e!="string"||!ri.test(e))throw new Error(`visi: ${t} is ${mo(e)}. It must be a hex colour such as "#3b6cff"`);let o=e.length===4?[...e.slice(1)].map(n=>n+n).join(""):e.slice(1),a=n=>parseInt(o.slice(n,n+2),16)/255;return[a(0),a(2),a(4)]}function gt(e,t){let o=Math.min(1,Math.max(0,t))*(e.length-1),a=Math.floor(o);return qn(e[a],e[Math.min(e.length-1,a+1)],o-a)}function Yn(e){if(e===void 0)return he;if(e===null||typeof e!="object"||Array.isArray(e))throw new Error("visi: colours must be an object with any of turn, tint and feelings");for(let i of Object.keys(e))if(!ii.includes(i))throw new Error(`visi: colours has no part named "${i}". Its parts are turn, tint and feelings`);let{turn:t,tint:o,feelings:a}=e;if(t!==void 0&&!(typeof t=="number"&&Number.isFinite(t)))throw new Error(`visi: colours.turn is ${mo(t)}. It must be a number of degrees`);let n=o===void 0?null:Wn(o,"colours.tint");if(a!==void 0&&(a===null||typeof a!="object"||Array.isArray(a)))throw new Error("visi: colours.feelings must be an object of feelings, each with a list of hex colours");let s={};for(let[i,c]of Object.entries(a??{})){if(!q.includes(i))throw new Error(`visi: colours.feelings has no feeling named "${i}". The feelings are ${q.join(", ")}`);if(!Array.isArray(c))throw new Error(`visi: colours.feelings.${i} is ${mo(c)}. It must be a list of two or more hex colours`);if(c.length<2)throw new Error(`visi: colours.feelings.${i} has ${c.length===1?"1 colour":"no colours"}. It needs two or more`);s[i]=c.map((l,f)=>Wn(l,`colours.feelings.${i}[${f}]`))}let h=i=>{let c=[];for(let l=0;l<i.length;l+=3){let f=[i[l],i[l+1],i[l+2]];t!==void 0&&(f=It(f,t)),n&&(f=qn(f,n,si)),c.push(...f)}return c},r={};for(let i of q){let c=s[i],l=he[i];if(!c&&t===void 0&&!n){r[i]=l;continue}let f=c?ye.flatMap((w,p)=>gt(c,po*p/(ye.length-1))):l.ramp,m=c?K(gt(c,po),gt(c,(1+po)/2),gt(c,1)):l.body;r[i]={...l,ramp:h(f),body:h(m)}}return r}var si,po,ii,ri,mo,qn,Gn=R(()=>{j();ce();si=.35,po=.5,ii=["turn","tint","feelings"],ri=/^#([0-9a-f]{3}|[0-9a-f]{6})$/i,mo=e=>typeof e=="string"?`"${e}"`:String(e);qn=(e,t,o)=>[e[0]+(t[0]-e[0])*o,e[1]+(t[1]-e[1])*o,e[2]+(t[2]-e[2])*o]});function wo(e,t){if(e.figure!==void 0&&!(e.figure in ne))throw new Error(`visi: no figure named "${e.figure}"`);let o=e.figure===void 0?void 0:ne[e.figure],a=e.head??o?.head??t?.head,n=e.body??o?.body??t?.body;if(a===void 0||n===void 0)throw new Error("visi: createVisi needs a figure, or a head and a body");if(!(a in te))throw new Error(`visi: no head named "${a}"`);if(!(n in Me))throw new Error(`visi: no body named "${n}"`);if(!ut(a,n))throw new Error(`visi: ${jn(a,n)}`);return{head:a,body:n}}function Un(e,t){if(e===null||typeof e!="object"||Array.isArray(e))throw new Error(`visi: ${t} must be an object`);let o=p=>new Error(`visi: in ${t}, ${p}`),a=e;for(let p of Object.keys(a))if(!di.includes(p))throw o(`there is no part named "${p}"`);let n=(p,d)=>{if(typeof d=="string"){if(!$e(Ge,d))throw o(`no feeling named "${d}"`);return}let u=d;if(!(u!==null&&typeof u=="object"&&[u.pleasure,u.arousal,u.dominance].every(b=>typeof b=="number"&&Number.isFinite(b))))throw o(`${p} must be a feeling's name or a point in pleasure, arousal and dominance`);if(u.until!==void 0&&u.until!==null&&!(typeof u.until=="number"&&Number.isFinite(u.until)))throw o(`${p}.until is ${Y(u.until)}. It must be a time in milliseconds or null`)};a.feeling!==void 0&&a.feeling!==null&&n("feeling",a.feeling),a.restingMood!==void 0&&n("restingMood",a.restingMood);let{hold:s,activity:h,spikiness:r,form:i,figure:c,head:l,body:f}=a;if(s!==void 0){if(!(typeof s=="number"&&Number.isFinite(s)&&s>=0))throw o(`hold is ${Y(s)}. It must be a number of seconds, 0 or more`);if(a.feeling===void 0||a.feeling===null)throw o("hold needs a feeling to hold")}if(h!==void 0&&!Wt.includes(h))throw o(`no activity named ${Y(h)}`);if(r!==void 0&&!(typeof r=="number"&&Number.isFinite(r)))throw o(`spikiness is ${Y(r)}. It must be a number`);if(i!==void 0&&i!=="figure"&&i!=="ball")throw o(`no form named ${Y(i)}`);if(c!==void 0&&!$e(ne,c))throw o(`no figure named ${Y(c)}`);if(l!==void 0&&!$e(te,l))throw o(`no head named ${Y(l)}`);if(f!==void 0&&!$e(Me,f))throw o(`no body named ${Y(f)}`);let m=c===void 0?void 0:ne[c],w={head:l??m?.head,body:f??m?.body};if(w.head!==void 0&&w.body!==void 0&&!ut(w.head,w.body))throw o(jn(w.head,w.body))}function ui(e){return Ue(e??"neutral")}function Kn(e){let t=wo(e??{}),o=e.ballWhileWorking??!0,a=Yn(e.colours),n={};if(e.presets!==void 0){if(e.presets===null||typeof e.presets!="object"||Array.isArray(e.presets))throw new Error("visi: presets must be an object of presets by name");for(let[d,u]of Object.entries(e.presets))Un(u,`preset "${d}"`),n[d]={...u}}let s={head:t.head,body:t.body,restingMood:ui(e?.restingMood),feeling:null,activity:"idle",form:"figure",spikiness:bt(e.spikiness??Vo)},h=new Set,r=null,i={voice:null,over:W.over,settleAt:null,turn:0,asked:new Set},c=(d,u=W.over,g=!1)=>{d.activity!==void 0&&d.activity!==s.activity&&(i.voice=null,i.turn++),(d.feeling!==void 0||d.restingMood!==void 0&&s.feeling===null)&&(i.over=u,i.settleAt=g&&d.feeling?Date.now()+u*1e3:null),s={...s,...d};for(let b of h)b()},l=null,f=d=>(l&&clearTimeout(l),l=null,o?d==="working"?(s.form!=="ball"&&(l=setTimeout(()=>{l=null,c({form:"ball"})},ia*1e3)),{activity:d}):{activity:d,form:s.activity==="working"?"figure":s.form}:{activity:d}),m=d=>{d!==s.activity&&c(f(d))},w=(d,u)=>(r&&clearTimeout(r),r=null,d===null?{feeling:null}:(u!==null&&(r=setTimeout(()=>{r=null,c({feeling:null})},Math.max(0,u-Date.now()))),{feeling:{...Ue(d),until:u}})),p={get state(){return s},subscribe(d){return h.add(d),()=>{h.delete(d)}},feel(d,u){let{hold:g,over:b,settleMotion:y}=u??{};if(b!==void 0&&!(typeof b=="number"&&Number.isFinite(b)))throw new Error(`visi: in feel(), over is ${Y(b)}. It must be a number of seconds`);if(y!==void 0&&typeof y!="boolean")throw new Error("visi: in feel(), settleMotion must be true or false");let M=b===void 0?W.over:Math.min(W.most,Math.max(W.least,b));c(w(d,g===void 0?null:Date.now()+g*1e3),M,y)},setRestingMood(d){c({restingMood:Ue(d)})},idle:()=>m("idle"),listen:()=>m("listening"),think:()=>m("thinking"),speak:()=>m("speaking"),work:()=>m("working"),accent(d,u){if(d!==void 0&&!fe.includes(d))throw new Error(`visi: no accent named ${Y(d)}. The accents are ${fe.join(", ")}`);let g=E=>new Error(`visi: in accent(), ${E}`);if(u!==void 0&&(u===null||typeof u!="object"||Array.isArray(u)))throw g("the settings must be an object with any of size, speed, side and lead");let b=u??{};for(let E of Object.keys(b))if(!ci.includes(E))throw g(`there is no setting named "${E}". The settings are size, speed, side and lead`);let{size:y,speed:M,side:x,lead:T}=b;if(y!==void 0&&!(typeof y=="number"&&Number.isFinite(y)&&y>=0))throw g(`size is ${Y(y)}. It must be a number, 0 or more`);if(M!==void 0&&!(typeof M=="number"&&Number.isFinite(M)&&M>0))throw g(`speed is ${Y(M)}. It must be a number above 0`);if(x!==void 0&&x!=="left"&&x!=="right")throw g(`side is ${Y(x)}. It must be "left" or "right"`);if(T!==void 0&&!(typeof T=="number"&&Number.isFinite(T)&&T>=0))throw g(`lead is ${Y(T)}. It must be a number of seconds, 0 or more`);if(s.form!=="figure"||!pa(s.activity,d))return;let L={which:d??"any",options:{}};y!==void 0&&(L.options.size=Math.min(li,y)),M!==void 0&&(L.options.speed=M),x!==void 0&&(L.options.side=x==="left"?-1:1),T!==void 0&&(L.lead=Math.min(hi,T));for(let E of i.asked)E(L)},voice(d){if(d!==null&&!(typeof d=="number"&&Number.isFinite(d)))throw new Error(`visi: voice() was given ${Y(d)}. It takes a number from 0 to 1, or null`);i.voice=d===null?null:bt(d)},form(d){l&&clearTimeout(l),l=null,c({form:d})},character(d){let{head:u,body:g}=wo(d,s);c({head:u,body:g})},setSpikiness(d){c({spikiness:bt(d)})},load(d){let u;if(typeof d=="string"){if(!$e(n,d))throw new Error(`visi: no preset named "${d}"`);u=n[d]}else Un(d,"load()"),u=d;let g=wo(u,s);if(u.restingMood!==void 0&&(g.restingMood=Ue(u.restingMood)),u.spikiness!==void 0&&(g.spikiness=bt(u.spikiness)),u.feeling!==void 0){let b=u.feeling!==null&&typeof u.feeling=="object"&&"until"in u.feeling?u.feeling.until??null:null,y=u.hold!==void 0?Date.now()+u.hold*1e3:b;Object.assign(g,w(y!==null&&y<=Date.now()&&u.hold===void 0?null:u.feeling,y))}u.form!==void 0?(l&&clearTimeout(l),l=null,g.form=u.form,u.activity!==void 0&&(g.activity=u.activity)):u.activity!==void 0&&u.activity!==s.activity&&Object.assign(g,f(u.activity)),c(g)}};return $n.set(p,{followPointer:e.followPointer??!0,feelings:a,live:i}),p}var li,hi,ci,$n,Xn,bt,jn,$e,Y,di,yo=R(()=>{Ye();qt();Gn();j();ce();ho();Vt();Pe();dt();li=3,hi=2,ci=["size","speed","side","lead"],$n=new WeakMap,Xn=e=>$n.get(e),bt=e=>Math.min(1,Math.max(0,e));jn=(e,t)=>`the ${e} head cannot sit on the ${t} body: its neck is too wide to end inside that head`,$e=(e,t)=>typeof t=="string"&&Object.prototype.hasOwnProperty.call(e,t),Y=e=>typeof e=="string"?`"${e}"`:String(e),di=["feeling","hold","activity","spikiness","figure","head","body","restingMood","form"]});var go,Vn=R(()=>{go={notice:9,bore:.9,rest:.45,lead:.07,focusRate:22,eyes:{hz:5,damping:.95},head:{hz:2.4,damping:.9,gain:1},body:{hz:1.3,damping:.95,gain:.45},tilt:.1,blinkGap:[1.4,3.6],leanIn:.35}});function pi(e,t,o,a){if(!e?.isConnected||e.checkVisibility?.({checkVisibilityCSS:!0,checkOpacity:!0})===!1)return null;let n=e.getBoundingClientRect(),s=t.getBoundingClientRect();return!n.width||!n.height||!s.width||!s.height?null:On({x:(n.left+n.width/2-s.left)*o.width/s.width,y:(n.top+n.height/2-s.top)*o.height/s.height},o,a)}function Jn(e,t){if(t==null)return e;let o=Date.now()-t;if(o<=0)return e;let a=1-.92*Zn(bo(o/2e3));return{...e,bounce:e.bounce*a,tremble:e.tremble*a,dart:e.dart*a}}function Qn(e,t,o={}){let a=e.getContext("webgl",{antialias:!1,premultipliedAlpha:!0});if(!a)throw new Error("visi: WebGL is not available");let n=Rn(a),s=Xn(t),h=s?.followPointer??!0,r=s?.feelings??he;if(r.calm.ramp.length!==Le*3||r.calm.body.length!==Re*3)throw new Error("visi: a feeling's colours do not match the shader");a.clearColor(0,0,0,0);let i=o,c=null,l=z=>{let C=e.getBoundingClientRect();c={x:z.clientX-C.left,y:z.clientY-C.top}},f=()=>{c=null},m=z=>{z.pointerType!=="mouse"&&(c=null)};window.addEventListener("pointermove",l),window.addEventListener("pointerdown",l),window.addEventListener("pointerup",m),document.documentElement.addEventListener("pointerleave",f),window.addEventListener("blur",f);let w=ma(),p=[],d=[],u=s?.live.turn,g=()=>{u!==s?.live.turn&&(u=s?.live.turn,p.length=0,d.length=0,lt(w))},b=z=>{g(),p.push(z)};s?.live.asked.add(b);let y={head:t.state.head,body:t.state.body},M=lo(r,te[y.head].feelings),x=oo(y),T=x,L=x,E=1,oe=new Uint8Array(512*3*4),A=ao(x,oe);n.table("uOutline",0,A.width,A.height,A.bytes);let F=t.state.feeling??t.state.restingMood,$=wt(F,Ne(he.calm),M),Se=Ne(Jn($,s?.live.settleAt)),xt={...ht[t.state.activity]},k=Ne($),_=Ne(k),Be=0,Ie=0,ts=[],os=[],Xe=new Array(Re*4).fill(0),xo={x:0,y:0,swirl:0},Oe=Ea(),re={x:0,y:0,swirl:0},vo=bn(),Mo=new Array(se*4).fill(0),ko=new Array(se*2).fill(0),O=fo(),ae=Ca(),So=yt(0,go.blinkGap),vt=0,Ao=0,G=0,as=z=>{let C=t.state,ee=i.still??!1,je=i.target,Mt=i.framing==="face",X={...Ko,...i.params};g();let Eo=C.activity==="speaking",zo=C.form==="figure"&&ae.amount<.02;if(ee)Ta(w),d.length=0;else{if(!zo)lt(w),d.length=0;else if(Eo||C.activity==="listening"){xa(w,d,F,z);for(let H of p){let et=H.which==="any"?wa(w):H.which;ba(w,d,et,F,H.lead,H.options)}}Sa(w,Eo&&zo?s?s.live.voice:null:0,rt(F).size),Ct(w,z)}p.length=0;let Lo=Nt(w),Ro=z*(1-Lo);ee||(G+=Ro);let Ae={width:e.clientWidth,height:e.clientHeight},kt=Math.min(window.devicePixelRatio||1,2),Ke=Math.round(Ae.width*kt),Ve=Math.round(Ae.height*kt);(e.width!==Ke||e.height!==Ve)&&(e.width=Ke,e.height=Ve,a.viewport(0,0,Ke,Ve)),(C.head!==y.head||C.body!==y.body)&&(y={head:C.head,body:C.body},T=x,L=oo(y),E=0,M=lo(r,te[y.head].feelings),wt(F,$,M)),E<1&&(E=ee?1:Math.min(1,E+z/sa),x=E>=1?L:pn(T,L,Zn(E)),A=ao(x,oe),n.table("uOutline",0,A.width,A.height,A.bytes));let Te=go,Po=je&&"current"in je,Fo=Mt?0:Zt,we=Po?pi(je.current,e,Ae,Fo):je;if(ee||we&&!Po){if(O=fo(),we&&Number.isFinite(we.x)&&Number.isFinite(we.y)){let B=Math.min(1,Math.max(-1,we.x)),H=Math.min(1,Math.max(-1,we.y));O.focus={x:B,y:H},O.head={x:B,y:H},O.body={x:B*Te.body.gain,y:H*Te.body.gain}}}else{ka(w)&&Hn(So,G,Te.blinkGap);let H=Cn(So,G,Te.blinkGap)?[0,0]:[1,1];Dn(O,h?In(c,Ae,Fo):null,Te,H,aa,z,we)}let _o=x.turn*Math.PI/180,Bo=Ra(w,O.head.x),ns=Bo*_o,Io=s?.live.over??W.over,De=C.feeling??C.restingMood;if(!fi(De,F)){let B=Math.hypot(De.pleasure-F.pleasure,De.arousal-F.arousal,De.dominance-F.dominance);F=De,wt(F,$,M),ee||(Ie+=ot.kick*$.pop*Math.min(1,B/ta)*Math.min(1,oa/Io))}let Oo=ht[C.activity],Do=Jn($,s?.live.settleAt);if(ee)ca(Se,Do),da(xt,Oo),Be=0,Ie=0;else{ha(Se,Do,z,Io),Ot(xt,Oo,z,W.over);let B=2*Math.PI*ot.hz,H=Math.max(1,Math.ceil(z*120));for(let et=0;et<H;et++)Ie+=(-B*B*Be-2*ot.damping*B*Ie)*(z/H),Be+=Ie*(z/H)}Oa(Se,xt,k),ee||Ga(xo,k,X.flow,w,Ro),Fa(k,w,_),za(w,Oe),Ua(xo,Oe,re);let St=k.bounce*Math.abs(Math.sin(G*5.2)),ss=k.tremble*Math.sin(G*41)*(.6+.4*Math.sin(G*7.3)),Ho=k.dart*Math.tanh(5*Math.sin(G*2.3))*(.75+.25*Math.sin(G*.9)),Co=Math.exp(.16*Be+.05*St);n.set("uRes",Ke,Ve),n.set("uRange",A.headRange,A.bodyRange),n.set("uHead",x.wide,x.half,x.pivot,x.depth),n.set("uDrift",x.drift*x.wide),n.set("uBody",x.top,x.base,x.neck,x.widest);let No=[ns,O.head.y*_o*.6-_.nod,O.tilt+_.roll];n.set("uTurn",...No),n.set("uOpen",O.openLeft,O.openRight);let Wo=(O.gaze.x+_.gazeX+Ho)*Ft.x*x.wide,is=(O.gaze.y+_.gazeY+.3*Ho)*Ft.y*x.half;n.set("uGaze",Wo,is),n.set("uSway",O.body.x*Qo+Pa(w)),n.set("uReach",Bo*_t.x+.0035*ss,O.head.y*_t.y+_.lift+.016*St+.02*Be),n.set("uZoom",1+ea*Te.leanIn*O.interest+_.lean);let J=x.eyes,rs=_.eyeSize*_.eyeWide*(1+Math.max(_.uneven,0));n.set("uEye",J.x,J.y,J.halfWide,J.halfTall),n.set("uPill",J.pill),n.set("uEyeSize",_.eyeSize*Math.min(1,yn(x,Math.abs(Wo))/Math.max(rs,.001))),n.set("uEyeForm",_.eyeWide,_.eyeTall,(J.swing*_.eyeTilt-J.tilt)*Math.PI/180,_.uneven),n.set("uLids",_.lidTop,_.lidTopLean,_.lidBottom,_.lidBottomLean);let He=bo(C.spikiness),qo=Math.min(1,He/Jo);n.set("uFur",na*X.fur*k.fur*He*Oe.fur),n.set("uShow",qo,qo),n.set("uRag",k.furRag);let At=k.headWide/Math.sqrt(Co),Tt=k.headTall*Co;n.set("uWide",At,k.shoulders),n.set("uChin",bo((X.chin+k.chin-Lt)/(1-Lt))),n.set("uTall",Tt),n.set("uSag",_.sag-.012*St),n.set("uFlowed",re.x,re.y,re.swirl);let Yo=Math.hypot(k.flowX,k.flowY)||1;n.set("uFlow",k.flowX/Yo,k.flowY/Yo,k.swirl),n.setList("uRamp",3,Dt(k.ramp,G,Ee.swing,ts,k.hue)),n.setList("uPatchColor",3,Dt(k.body,G+40,Ee.swing,os,k.hue));let ls=Math.sqrt(Math.min(1.2,x.widest/Zo));for(let B=0;B<ge.length;B++){let H=ge[B];Xe[B*4]=H.x*x.widest+Ee.wander*Math.sin(re.x*1.3+re.swirl*.8+B*2.1),Xe[B*4+1]=x.top-H.depth+Ee.wander*Math.sin(re.y*1.3+re.swirl*.8+B*1.7+1.57),Xe[B*4+2]=H.radius*ls}n.setList("uPatch",4,Xe),n.set("uSlide",Ee.slide),n.set("uGlow",X.glow*k.glow),n.set("uSoft",X.soft),n.set("uBreath",Math.sin(G*1.3));let hs=Math.hypot(O.headSpeed.x,O.headSpeed.y),Je=$a(k,X.waveLength,X.spikeSize),Go=Je.length;Ya(ae,C.form==="ball",null,ee,O.interest,hs,k.furPace*(1-Lo),Go,k.furUp,k.furOften,z,X.spins>0?1/X.spins:0,Je.rag,Je.gap),ee||Xa(w,ae,k,Je,z);let le=S.radius*X.ballSize,[Ze,Qe]=ae.waves;n.set("uBall",ae.amount),Sn(vo,$,G,x,At,Tt,Math.min(1,He/tt),ee,z);let Et=Math.min(1,Math.max(0,ae.amount/.3)),Uo=An(vo,x,No,At,Tt,1-Et*Et*(3-2*Et),Mo,ko),$o=Mt?Ka(Ae,x,{amount:ae.amount,radius:le,feel:k,spikiness:He}):null;n.set("uFace",Mt?1:0),n.set("uUnit",($o?.unit??uo(Ae))*kt),n.set("uLift",$o?.lift??Zt),n.setList("uBlob",4,Mo),n.setList("uBlobFat",2,ko),n.set("uBlobs",Uo<0?0:1,.003+.02*Math.max(Uo,0)),n.set("uSpin",ae.turned*X.spins*2*Math.PI),n.set("uBallR",le);let zt=Math.min(1,S.eyeReach*le/(J.x+J.halfWide),S.eyeReach*le/(S.eyeRise*le+J.halfTall)),cs=Math.min(S.eyeRise*le,Math.max(-S.eyeRise*le,J.y*zt));n.set("uBallEye",zt,cs/zt),n.set("uWobble",ae.wobble),n.set("uClock",G),n.set("uWaveA",Ze.x,Ze.y,Ze.z,Xt(Ze,Oe)),n.set("uWaveB",Qe.x,Qe.y,Qe.z,Xt(Qe,Oe)),n.set("uSpike",S.spikeGap*X.spikeSize*k.furFine,le*S.spikeHeight*He*(.8+.2*O.interest)*(.6+.4*Math.min(k.fur,1.5)),Go),a.clear(a.COLOR_BUFFER_BIT),a.drawArrays(a.TRIANGLES,0,3)},To=z=>{let C=Math.min((z-(Ao||z))/1e3,.1);Ao=z,as(C),vt=requestAnimationFrame(To)};return vt=requestAnimationFrame(To),{update(z){i=z},destroy(){cancelAnimationFrame(vt),s?.live.asked.delete(b),window.removeEventListener("pointermove",l),window.removeEventListener("pointerdown",l),window.removeEventListener("pointerup",m),document.documentElement.removeEventListener("pointerleave",f),window.removeEventListener("blur",f)}}}var fi,Zn,bo,es=R(()=>{Ye();qt();j();ce();ja();Va();Pn();Ut();ho();Pe();dt();Nn();Kt();io();yo();Vn();fi=(e,t)=>e.pleasure===t.pleasure&&e.arousal===t.arousal&&e.dominance===t.dominance,Zn=e=>e*e*(3-2*e),bo=e=>Math.min(1,Math.max(0,e))});var mi=ds(()=>{es();yo();Pe();ce();Ye();window.VisiCore={mount:Qn,createVisi:Kn,FIGURE_NAMES:Qt,FEELING_NAMES:q,ACCENT_NAMES:fe}});mi();})();
/*
MIT License

Copyright (c) 2026 joshkim456

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
