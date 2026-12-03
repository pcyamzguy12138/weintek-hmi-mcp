// Source: pcyamzguy12138/weintek-hmi-mcp
if(o.reviewOnly && o.states){
 const current=val(),i=o.states.findIndex(s=>s.value===current),state=o.states[i];
 const isSwitch=k==='多态开关';
 v.classList.add(isSwitch?'cmd':'value');v.dataset.stateValue=String(current);
 if(state?.fill){
   v.style.backgroundColor=state.fill;
   const [r,g,b]=state.fill.slice(1).match(/../g).map(x=>parseInt(x,16)/255).map(x=>x<=0.04045?x/12.92:((x+0.055)/1.055)**2.4);
   if(!st['文字色'])v.style.color=0.2126*r+0.7152*g+0.0722*b>0.179?'#111':'#fff';
 }
 if(state?.picture){
   Object.assign(v.style,{border:'0',borderRadius:'0',padding:'0',appearance:'none'});
   const img=document.createElement('img'),pic=state.picture;
   img.src='data:image/'+({PNG:'png',BMP:'bmp',JPEG:'jpeg'}[pic['格式']])+';base64,'+pic['数据块'].join('');
   img.alt='';Object.assign(img.style,{position:'absolute',inset:'0',width:'100%',height:'100%',objectFit:o.pictureFit==='原尺寸'?'none':'fill',pointerEvents:'none'});v.append(img);
 }
 const label=document.createElement('span');label.style.position='relative';
 label.textContent=state?state.caption:'未定义 ('+current+')';v.append(label);
 if(isSwitch){
   v.title+=' · 命令：'+o.writePoint;v.disabled=i<0;
   v.onclick=()=>{if(i>=0){values.set(o.writePoint,o.states[(i+1)%o.states.length].value);show(p.id)}};
 }
}
