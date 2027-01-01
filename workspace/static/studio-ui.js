'use strict';
// Reviewed packages own descriptions; Studio owns DOM, transport and lifecycle.
window.studioPackageUI=(()=>{
  const node=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;};
  const button=(label,run,cls='')=>{const b=node('button',cls,label);b.type='button';b.onclick=run;return b;};
  const option=(select,value,label)=>{const o=node('option','',label);o.value=value;select.append(o);};
  const selectedTabs=new Map();
  let deviceRequest;
  function audioDevices(){
    if(!deviceRequest)deviceRequest=api('/api/audio/devices').then(r=>r.json()).finally(()=>deviceRequest=null);
    return deviceRequest;
  }
  const setupRequests=new Map();
  function audioSetup(panel,options){
    const {audio:{setup},packageId,widgetKey}=options;
    const key=JSON.stringify([packageId,widgetKey,setup.provider]);
    const status=node('small','muted',setup.missing);
    status.setAttribute('role','status');
    const retry=button(setup.retry,()=>run('manual'));
    panel.append(status,retry);
    async function run(trigger){
      if(!panel.isConnected)return;
      if(trigger==='manual')setupRequests.delete(key);
      if(!setupRequests.has(key)){
        setupRequests.set(key,api('/api/audio/setup',{method:'POST',
          body:JSON.stringify({packageId,widgetKey,trigger}),signal:null}).then(r=>r.json()));
      }
      retry.disabled=true;
      status.textContent=setup.starting;
      try{
        const result=await setupRequests.get(key);
        status.textContent=result.opened?setup.opened:setup.missing;
      }catch(error){
        status.textContent=error.message;
      }finally{retry.disabled=false;}
    }
    if(setup.trigger==='firstOpen'&&packageId&&widgetKey)run('firstOpen');
  }
  function audioLibrary(panel,audio,values,save){
    const keys=Object.keys(audio.clips);
    const status=node('small','muted','Loading sounds…'), list=node('div','audio-files');
    const search=node('input'), box=node('section','audio-board');
    search.placeholder='Search MP3 and WAV';
    search.type='search';
    status.setAttribute('role','status');
    let board, files=[], group=-1, page=0, rootPage=0, moving=null, busy=false;
    const size=keys.length;
    const items=()=>group<0?board.items:board.items[group].items;
    const canvas=document.getElementById('core-canvas');
    const choose=button('Choose folder',()=>run('choose'));
    const open=button('Expand board',()=>expand());
    panel.append(choose,status,open,search,list);
    const observer=new MutationObserver(()=>{
      if(!status.isConnected){
        observer.disconnect();
        document.removeEventListener('dragover',over);
        document.removeEventListener('drop',drop);
        box.remove();
      }
    });
    observer.observe(document.body,{childList:true,subtree:true});
    function expand(){
      if(!board||!canvas)return;
      if(!box.isConnected)(canvas.closest('.core-screen')||canvas).after(box);
      paint();
    }
    function target(e){
      return moving&&status.isConnected&&e.target.closest('#core-canvas .canvas-widget.selected');
    }
    function over(e){
      if(target(e)){e.preventDefault();if(!box.isConnected)expand();}
    }
    function drop(e){
      if(target(e)){e.preventDefault();expand();place(group);box.scrollIntoView({block:'nearest'});}
    }
    document.addEventListener('dragover',over);
    document.addEventListener('drop',drop);
    function drag(n,data){
      n.draggable=true;
      n.ondragstart=e=>{
        moving=data;
        e.dataTransfer.setData('text/plain',n.textContent);
        e.dataTransfer.effectAllowed=data.file?'copy':'move';
      };
      n.ondragend=()=>moving=null;
    }
    function zone(n,dest,at){
      n.ondragover=e=>{
        if(!moving)return;
        e.preventDefault();e.stopPropagation();n.classList.add('drop-target');
      };
      n.ondragleave=()=>n.classList.remove('drop-target');
      n.ondrop=e=>{
        n.classList.remove('drop-target');
        if(!moving)return;
        e.preventDefault();e.stopPropagation();
        place(dest,at);
      };
    }
    function place(dest,at){
      const data=moving;
      moving=null;
      if(data.file)run('add',{file:data.file,group:dest,at});
      else run('move',{...data,target:dest,at});
    }
    async function run(action,extra={}){
      if(busy)return;
      busy=true;
      choose.disabled=true;
      try{
        const result=await (await api('/api/audio/library',{method:'POST',signal:null,
          body:JSON.stringify({action,values:keys.map(k=>values[k]||''),group,...extra})})).json();
        if(!status.isConnected||result.cancelled)return;
        if(result.value){
          if(!save(result.value))return;
          values[keys[0]]=result.value;
        }
        board=result.board;
        if(action==='load'||action==='choose'){
          files=result.files||[];
          status.textContent=result.warning||(result.label?result.label+' · '+files.length+' files':'Choose a local MP3 / WAV folder.');
          showFiles();
        }
        if(action==='group'){group=-1;page=Math.floor((board.items.length-1)/size);}
        if(action==='add'&&extra.at===undefined&&extra.group===group)page=Math.floor((items().length-1)/size);
        if(box.isConnected)paint();
      }catch(error){status.textContent=error.message;}
      finally{busy=false;choose.disabled=false;}
    }
    function showFiles(){
      const matches=files.filter(f=>f.toLowerCase().includes(search.value.toLowerCase()));
      list.replaceChildren(button('Refresh folder',()=>run('load')));
      if(!matches.length)list.append(node('small','muted','No matching MP3 or WAV files.'));
      let start=0;
      function more(){
        for(const file of matches.slice(start,start+100)){
          const b=button(file,()=>{expand();run('add',{file,group});});
          b.title='Drag to the widget or click to add '+file;
          drag(b,{file});list.append(b);
        }
        start+=100;
        if(start<matches.length){
          const next=button('Show more',()=>{next.remove();more();});
          list.append(next);
        }
      }
      more();
    }
    search.oninput=showFiles;
    function paint(){
      const header=node('div','audio-tools'), grid=node('div','audio-grid');
      const count=Math.max(1,Math.ceil(items().length/size));
      page=Math.max(0,Math.min(count-1,page));
      const home=button('Home',()=>{page=group<0?0:rootPage;group=-1;paint();});
      zone(home,-1);
      const step=d=>{page=(page+d+count)%count;paint();};
      const name=node('input');
      name.placeholder='Group name';name.maxLength=48;
      const create=()=>{if(name.value.trim())run('group',{name:name.value});};
      name.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();create();}};
      header.append(home,node('strong','',group<0?'All sounds':board.items[group].name),
        button('‹',()=>step(-1)),node('span','',(page+1)+' / '+count),button('›',()=>step(1)));
      if(group<0)header.append(name,button('+ Group',create));
      header.append(button('Fold',()=>box.remove()));
      box.replaceChildren(header,grid,node('small','muted','Drop onto a group to file a sound. Drop on Home to move it back. Removing a group keeps its sounds.'));
      grid.style.setProperty('--columns',Math.ceil(size/2));
      for(let j=0;j<size;j++){
        const index=page*size+j, item=items()[index], tile=node('div','audio-pad');
        grid.append(tile);
        zone(tile,group,index);
        if(!item){tile.append(node('span','muted','+ Drop here'));continue;}
        const folder=!!item.items;
        const title=button((folder?'[+] ':'')+item.name,()=>{
          if(folder){rootPage=page;page=0;group=index;paint();}
          else rename();
        });
        title.title=item.name;
        if(folder){tile.classList.add('audio-group');zone(title,index);}
        drag(tile,{index,group});
        const tools=node('div','audio-tools');
        function rename(){
          const input=node('input');input.value=item.name;input.maxLength=48;
          const apply=()=>{if(input.value.trim())run('rename',{index,name:input.value});};
          input.onkeydown=e=>{if(e.key==='Enter')apply();if(e.key==='Escape')paint();};
          tile.replaceChildren(input,button('Save',apply),button('Cancel',paint));
          input.select();
        }
        const move=d=>{const at=index+d;if(at>=0&&at<items().length){page=Math.floor(at/size);run('move',{index,at});}};
        tools.append(button('‹',()=>move(-1)),button('›',()=>move(1)),button('Rename',rename),
          button('×',()=>run('remove',{index})));
        ['Move earlier','Move later','Rename','Remove'].forEach((label,i)=>{
          tools.children[i].title=label;
          tools.children[i].setAttribute('aria-label',label+' '+item.name);
        });
        if(!folder){
          const to=node('select');
          to.setAttribute('aria-label','Move '+item.name+' to group');
          option(to,'','Move to…');
          if(group!==-1)option(to,'-1','Home');
          board.items.forEach((g,i)=>{if(g.items&&i!==group)option(to,String(i),g.name);});
          to.onchange=()=>{if(to.value)run('move',{index,target:Number(to.value)});};
          if(to.options.length>1)tools.append(to);
        }
        tile.append(title,tools);
      }
    }
    run('load');
  }
  function fields(panel,schema,values,changed,options={}){
    const {sources={},metrics={},prefix='setting',owner=prefix,beforeTab}=options;
    if(schema.tabs){
      const bar=node('div','settings-tab-list');
      bar.setAttribute('role','tablist');
      bar.setAttribute('aria-label','Settings');
      const body=node('div','settings-tab-panel');
      body.setAttribute('role','tabpanel');
      body.id=prefix+'-tabpanel';
      const byKey=new Map(schema.fields.map(field=>[field.key,field]));
      function select(tab,index){
        selectedTabs.set(owner,tab.id);
        Array.from(bar.children).forEach((item,i)=>{
          item.setAttribute('aria-selected',String(index===i));
          item.tabIndex=index===i?0:-1;
        });
        body.setAttribute('aria-labelledby',bar.children[index].id);
        body.replaceChildren();
        beforeTab?.(body,tab.id);
        fields(body,{fields:tab.fields.map(key=>byKey.get(key))},values,changed,options);
      }
      schema.tabs.forEach((tab,i)=>{
        const item=button(tab.label,()=>select(tab,i));
        item.id=prefix+'-tab-'+tab.id;
        item.setAttribute('role','tab');
        item.setAttribute('aria-controls',body.id);
        item.onkeydown=event=>{
          const count=schema.tabs.length;
          const index={ArrowLeft:(i+count-1)%count,ArrowRight:(i+1)%count,Home:0,End:count-1}[event.key];
          if(typeof index!=='number')return;
          event.preventDefault();
          select(schema.tabs[index],index);
          bar.children[index].focus();
        };
        bar.append(item);
      });
      panel.append(bar,body);
      const index=Math.max(0,schema.tabs.findIndex(tab=>tab.id===selectedTabs.get(owner)));
      select(schema.tabs[index],index);
      return;
    }
    for(const field of schema.fields){
      const value=values[field.key]??field.default;
      const audio=options.audio;
      if(audio && Object.hasOwn(audio.clips,field.key)){
        if(audio.library){
          if(field.key===Object.keys(audio.clips)[0])audioLibrary(panel,audio,values,options.saveBoard);
          continue;
        }
        const row=node('div','property-field',field.label);
        const file=node('input');file.type='file';file.accept='.mp3,audio/mpeg';
        file.onchange=async()=>{
          if(!file.files.length)return;
          if(file.files[0].size>3000000){notice('Select an MP3 under 3 MB.',true);file.value='';return;}
          const form=new FormData();form.append('clip',file.files[0]);
          file.disabled=true;
          try{
            const data=await (await api('/api/audio/clips',{method:'POST',body:form})).json();
            if(file.isConnected)changed(field.key,data.value);
          }catch(error){notice(error.message,true);}
          finally{file.disabled=false;}
        };
        if(value)row.append(node('span','',value.slice(65)),button('Remove',()=>changed(field.key,'')));
        row.append(file);panel.append(row);continue;
      }
      const role=audio && ['microphone','output','monitor'].find(k=>audio[k]===field.key);
      if(role){
        const row=node('div','property-field',field.label),select=node('select');
        select.setAttribute('aria-label',field.label);
        option(select,'',role==='output'?'Select audio destination':'Off');
        row.append(select);
        if(role==='microphone')row.append(node('small','muted','Deploy sends your microphone to the selected virtual output while Studio is connected, even when folded. Stop only ends the clip.'));
        panel.append(row);
        select.onchange=()=>changed(field.key,select.value);
        audioDevices().then(devices=>{
          for(const d of devices[role])option(select,d.id,d.name);
          if(value&&!devices[role].some(d=>d.id===value))option(select,value,'Unavailable - reselect device');
          select.value=value;
          if(role==='output'&&audio.setup){
            if(devices.windows&&!devices.output.length)audioSetup(row,options);
            else row.append(node('small','muted',devices.windows?audio.setup.ready:audio.setup.linux));
          }
        }).catch(error=>notice(error.message,true));
        continue;
      }
      if(sources[field.key]==='local.photos'){
        options.photos(panel,field,value,next=>changed(field.key,next));
        continue;
      }
      const source=sources[field.key],choices=source==='pc.drives'?[{value:'all',label:options.allDrivesLabel??'All drives (2 at a time)'},...[...new Set([...(metrics.disks||[]).map(d=>d.name),value].filter(v=>v&&v!=='all'))].map(value=>({value,label:value.replace(/\\$/, '')}))]:field.options;
      const wrap=node('label','property-field'+(field.type==='boolean'?' app-setting-toggle':''),field.label),input=node(choices?'select':'input');
      input.id=prefix+'-'+field.key;input.dataset.setting=field.key;if(prefix==='app-setting')input.dataset.appSetting=field.key;
      if(choices){for(const choice of choices)option(input,choice.value,choice.label);input.value=value;}
      else if(field.type==='boolean'){input.type='checkbox';input.checked=value;}
      else{input.type=['integer','number'].includes(field.type)?'number':['color','url'].includes(field.type)?field.type:'text';input.value=value;if(field.maxLength)input.maxLength=field.maxLength;if(field.min!=null){input.min=field.min;input.max=field.max;input.step=field.step;input.required=true;}}
      input.onchange=()=>{if(!input.checkValidity()){input.reportValidity();return;}changed(field.key,field.type==='boolean'?input.checked:['integer','number'].includes(field.type)?Number(input.value):input.value);};
      wrap.append(input);
      if(field.help)wrap.append(node('small','muted',field.help));
      if(options.activity&&Object.hasOwn(options.activity,field.key)){
        wrap.append(node('small','muted','After Deploy, Studio checks whether '+options.activity[field.key]+' is running and shares its on/off status with this app on Core.'));
      }
      panel.append(wrap);
    }
  }
  function create({api,onConnectionsChange,onError}){
    const cache=new Map(),loading=new Set(),previewRequests=new Set(),thumbnails=new Map();
    // Connection records are owned/shared by the trusted provider, not a widget.
    // Requests still authenticate the installed package/widget at the endpoint.
    const identity=b=>b.descriptor.connection.provider;
    const endpoint=(b,op)=>'/api/studio/integrations/'+encodeURIComponent(b.packageId)+'/'+encodeURIComponent(b.widgetKey)+'/'+op;
    const call=async(b,op,body)=>{const response=await api(endpoint(b,op),op==='list'?{}:{method:'POST',body:JSON.stringify(body||{})});return response.json();};
    const remember=(b,data)=>{if(data.items)cache.set(identity(b),data.items);};
    async function load(b,background=false){
      const key=identity(b);if(loading.has(key))return;loading.add(key);
      try{remember(b,await call(b,'list'));onConnectionsChange();}catch(e){if(!background)onError(e.message);}finally{loading.delete(key);}
    }
    function picker(panel,b,values,changed){
      const config=b.descriptor.connection,key=identity(b),items=cache.get(key)||[];
      const wrap=node('label','property-field',config.label),select=node('select');select.dataset.connectionKey=config.key;
      option(select,'','Choose a '+config.itemLabel);for(const item of items)option(select,item.id,item.name);
      if(values[config.key]&&!items.some(item=>item.id===values[config.key]))option(select,values[config.key],'Unavailable '+config.itemLabel+' - choose another');
      select.value=values[config.key]||'';select.onchange=()=>changed(config.key,select.value);wrap.append(select);panel.append(wrap,button(config.manageLabel,()=>manage(b),'studio-manage-connections'));
      if(!cache.has(key)&&!loading.has(key))load(b);
    }
    function manage(b){
      const config=b.descriptor.connection,dialog=node('dialog','studio-connections-dialog');dialog.id='studio-connections';
      const heading=node('div','studio-connections-heading');heading.append(node('h3','',config.title),button('Close',()=>dialog.close()));
      const notice=node('p','muted studio-connection-notice');notice.setAttribute('role','status');
      const list=node('div','studio-connection-list'),form=node('form','studio-connection-form');
      dialog.append(heading,node('p','muted','Connections belong to this app on this PC. Access codes are protected by your Windows account and are never sent to Core.'),notice,list,form);
      let editing=null,pending=null,saving=false,polling=false,timer=null;
      const message=(text,error=false)=>{notice.textContent=text;notice.classList.toggle('error',error);};
      const items=()=>cache.get(identity(b))||[];
      function updateRowStatus(row,item){
        const status=row.querySelector('.studio-connection-status');
        status.textContent=item.status?.connection||'Not connected';
        status.classList.toggle('is-connected',status.textContent==='Connected');
        row.querySelector('.studio-connection-host').textContent=item.host;
      }
      async function refresh(live=false){
        const previous=cache.get(identity(b));
        const data=await call(b,'list');if(!dialog.open||(live&&(saving||previous!==cache.get(identity(b)))))return;remember(b,data);
        const rows=[...list.querySelectorAll('.studio-connection-row')];
        if(!live||rows.length!==items().length||rows.some(row=>!items().some(item=>item.id===row.dataset.connectionId)))renderList();
        else for(const row of rows)updateRowStatus(row,items().find(item=>item.id===row.dataset.connectionId));
      }
      async function poll(){
        if(polling)return;polling=true;
        try{if(dialog.open&&!saving)await refresh(true);}catch(e){if(dialog.open)message(e.message,true);}
        finally{polling=false;if(dialog.open)timer=setTimeout(poll,2000);}
      }
      function renderList(){
        list.replaceChildren();
        if(!items().length)list.append(node('p','muted','No connections yet. Add your first '+config.itemLabel+' below.'));
        for(const item of items()){
          const row=node('section','studio-connection-row');row.dataset.connectionId=item.id;
          const summary=node('div','studio-connection-summary');
          summary.append(node('strong','',item.name),node('span','studio-connection-status'),node('span','muted studio-connection-host'));
          row.append(summary);updateRowStatus(row,item);
          const actions=node('div','studio-connection-actions');actions.append(button('Edit',()=>edit(item)),button('Reconnect',async()=>{
            try{remember(b,await call(b,'reconnect',{id:item.id}));if(dialog.open){renderList();message('Reconnect requested. Status updates automatically.');}}catch(e){if(dialog.open)message(e.message,true);}
          }),button('Remove',async()=>{
            if(!confirm('Remove '+item.name+'? Widgets using this connection will need another selection.'))return;
            try{remember(b,await call(b,'remove',{id:item.id}));if(dialog.open){if(editing?.id===item.id)edit(null);renderList();}}catch(e){if(dialog.open)message(e.message,true);}
          },'danger-quiet'));row.append(actions);list.append(row);
        }
        const tools=node('div','studio-connection-tools');
        tools.append(button('Add '+config.itemLabel,()=>edit(null)),button('Refresh status',async()=>{try{await refresh();}catch(e){message(e.message,true);}}));
        list.append(tools);
      }
      function edit(item){
        if(saving)return;editing=item;pending=null;message('');form.replaceChildren(node('h4','',(item?'Edit ':'Add ')+config.itemLabel));
        const inputs={};
        const discoveryKeys=new Set(['name','host','serial']);
        const fields=[...config.fields.filter(field=>discoveryKeys.has(field.key)),...config.fields.filter(field=>!discoveryKeys.has(field.key))];
        for(const field of fields){
          const wrap=node('label','property-field',field.label),input=node(field.type==='choice'?'select':'input');input.dataset.connectionField=field.key;input.id='connection-'+field.key;
          const printerModel=b.descriptor.api===1&&config.provider==='bambu-lan'&&field.key==='model';
          if(field.type==='choice'){
            if(printerModel||field.required)option(input,'',printerModel?'Choose a printer model':'Choose '+field.label.toLowerCase());
            for(const choice of field.options)if(!printerModel||choice.value!=='generic')option(input,choice.value,choice.label);
          }
          else input.type=field.type==='secret'?'password':field.type==='boolean'?'checkbox':'text';
          if(field.type==='boolean')input.checked=!!item?.[field.key];
          else if(field.type==='choice')input.value=[...input.options].some(o=>o.value===item?.[field.key])?item[field.key]:input.options[0].value;
          else input.value=field.type==='secret'?'':item?.[field.key]||'';
          input.required=(printerModel||!!field.required)&&!(field.type==='secret'&&item);input.autocomplete='off';if(field.maxLength)input.maxLength=field.maxLength;
          wrap.append(input);if(field.type==='secret'&&item)wrap.append(node('small','muted','Leave blank to keep the saved value.'));if(field.help)wrap.append(node('small','muted',field.help));form.append(wrap);inputs[field.key]=input;
        }
        if(config.setupHelp)form.append(node('p','muted',config.setupHelp));
        const discovery=node('div','studio-connection-discovery');
        const search=button('Search local network',async()=>{
          const picker=node('dialog','studio-connections-dialog studio-discovery-dialog');
          const title=node('h3','','Search local network');title.id='studio-discovery-title';
          picker.setAttribute('aria-labelledby',title.id);
          const state=node('p','muted','Searching local network…');state.setAttribute('role','status');
          const results=node('div','studio-search-results');
          let selected=null;
          const add=button('Use printer',()=>{
            for(const key of discoveryKeys)if(inputs[key]&&typeof selected[key]==='string')inputs[key].value=selected[key];
            resetApproval();picker.close();
          },'primary');
          add.disabled=true;
          const actions=node('div','studio-discovery-actions');
          actions.append(button('Cancel',()=>picker.close()),add);
          picker.append(title,state,results,actions);
          picker.addEventListener('close',()=>picker.remove(),{once:true});
          dialog.append(picker);picker.showModal();
          try{
            const data=await call(b,'discover');if(!picker.open)return;
            state.textContent=data.items?.length?'':'No devices found. You can enter the address and serial manually.';
            for(const found of data.items||[]){
              const choice=node('label','studio-discovery-choice'),radio=node('input');
              radio.type='radio';radio.name='studio-discovered-device';
              radio.onchange=()=>{selected=found;add.disabled=false;};
              const details=node('span','studio-discovery-details');
              details.append(node('strong','',found.name),node('span','muted',found.host+' · '+found.serial));
              choice.append(radio,details);results.append(choice);
            }
          }catch(e){if(picker.open)state.textContent=e.message;}
        });
        search.setAttribute('aria-haspopup','dialog');
        discovery.append(search);form.insertBefore(discovery,form.children[1]||null);
        const submitLabel=item?'Save changes':'Add';
        const approval=node('section','studio-certificate');approval.hidden=true;const submit=node('button','primary',submitLabel);submit.type='submit';form.append(approval,submit);
        function updateSubmit(){submit.disabled=saving||Object.values(inputs).some(input=>input.tagName==='SELECT'&&input.required&&!input.value);}
        function resetApproval(){pending=null;approval.hidden=true;submit.textContent=submitLabel;updateSubmit();}
        for(const input of Object.values(inputs))input.addEventListener('input',resetApproval);
        updateSubmit();
        form.onsubmit=async event=>{
          event.preventDefault();if(saving)return;saving=true;submit.disabled=true;search.disabled=true;message('');
          const candidate=Object.fromEntries(config.fields.map(field=>[field.key,field.type==='boolean'?inputs[field.key].checked:field.type==='secret'?inputs[field.key].value:inputs[field.key].value.trim()]));if(editing)candidate.id=editing.id;
          for(const input of Object.values(inputs))input.disabled=true;
          try{
            const keepConnection=config.provider==='bambu-lan'&&item&&candidate.host===item.host&&candidate.serial===item.serial&&!candidate.code;
            if(!pending&&!keepConnection){
              const result=await call(b,'probe',{host:candidate.host});if(!dialog.open)return;
              pending={...candidate,pin:result.pin};approval.replaceChildren(node('strong','','Approve device certificate'),node('p','muted','Compare this SHA-256 fingerprint with a trusted connection before sending the access code.'),node('code','studio-fingerprint',result.pin));approval.hidden=false;submit.textContent=item?'Trust certificate & save':'Trust certificate & add';
            }else{
              const result=await call(b,'save',pending||candidate);remember(b,result);if(!dialog.open)return;
              for(const field of config.fields)if(field.type==='secret')inputs[field.key].value='';pending=null;renderList();saving=false;edit(null);message('Connection saved. Choose it for a widget, then Save and Deploy.');
            }
          }catch(e){if(dialog.open)message(e.message,true);}
          finally{saving=false;search.disabled=false;for(const input of Object.values(inputs))input.disabled=false;updateSubmit();}
        };
      }
      renderList();edit(null);document.body.append(dialog);
      dialog.addEventListener('close',()=>{clearTimeout(timer);pending=null;form.replaceChildren();dialog.remove();onConnectionsChange();});dialog.showModal();poll();
    }
    function presentation(binding,values){
      const config=binding?.descriptor?.presentation;if(!config)return {};
      const source=config.source,connection=binding.descriptor.connection;
      if(source.scope==='setting')return config.presets.find(preset=>preset.value===(values.packageSettings?.[source.key]??values[source.key]??binding.descriptor.settings?.fields.find(f=>f.key===source.key)?.default))||{};
      const key=identity(binding),items=cache.get(key);
      if(!items&&values[connection.key]&&!previewRequests.has(key)){
        previewRequests.add(key);load(binding,true);
      }
      const device=items?.find(item=>item.id===values[connection.key]);
      const preset=config.presets.find(preset=>preset.value===device?.[source.key]);
      const preview={...preset,connectionName:device?.name};
      const thumbnail=device?.thumbnail;
      if(!preset||!thumbnail||!/^[A-Za-z0-9+/]{1,8192}={0,2}$/.test(thumbnail)||thumbnail.length%4)return preview;
      if(!thumbnails.has(thumbnail)){
        const bytes=Uint8Array.from(atob(thumbnail),character=>character.charCodeAt(0));
        thumbnails.set(thumbnail,URL.createObjectURL(new Blob([bytes],{type:'image/png'})));
      }
      return {...preview,imageUrl:thumbnails.get(thumbnail)};
    }
    return {picker,presentation,preview:(binding,ids)=>call(binding,'preview',{ids}),clear:()=>{
      cache.clear();previewRequests.clear();
      for(const url of thumbnails.values())URL.revokeObjectURL(url);
      thumbnails.clear();
    }};
  }
  function artwork(parent,shapes){
    if(!shapes?.length)return;
    const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 100 100');svg.setAttribute('aria-hidden','true');svg.classList.add('package-artwork');
    for(const shape of shapes){const p=shape.points,node=document.createElementNS(ns,shape.type==='polygon'?'polygon':shape.type==='oval'?'ellipse':'rect');
      node.setAttribute('fill',shape.fill==='accent'?'var(--widget-accent)':shape.fill);
      const attrs=shape.type==='polygon'?{points:p.reduce((s,v,i)=>s+(i?' ':'')+v,'')}:shape.type==='oval'?{cx:(p[0]+p[2])/2,cy:(p[1]+p[3])/2,rx:(p[2]-p[0])/2,ry:(p[3]-p[1])/2}:{x:p[0],y:p[1],width:p[2]-p[0],height:p[3]-p[1],...(shape.type==='roundRect'?{rx:p[4],ry:p[5]}:{})};
      for(const [key,value] of Object.entries(attrs))node.setAttribute(key,String(value));svg.append(node);
    }parent.append(svg);
  }
  return {fields,create,artwork};
})();
