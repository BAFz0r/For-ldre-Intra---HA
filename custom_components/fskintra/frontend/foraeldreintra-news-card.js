const FSK_TYPES = [["frp","News"],["msg","Messages"],["doc","Documents"],["hwk","Homework"],["pht","Photos"],["pln","Week plans"],["all","All content"]];
class ForaeldreintraNewsCard extends HTMLElement {
  static getStubConfig() { return {title:"Nyt fra skolen",count:3,content_type:"frp",show_sender:true,show_date:true,show_children:false,show_text:true}; }
  static getConfigElement() { return document.createElement("foraeldreintra-news-card-editor"); }
  setConfig(config) {
    this._config={...ForaeldreintraNewsCard.getStubConfig(),...config};
    const n=Number(this._config.count);this._config.count=Number.isFinite(n)?Math.max(1,Math.min(20,Math.floor(n))):3;
    if(!FSK_TYPES.some(([key])=>key===this._config.content_type))this._config.content_type="frp";
    this._requestKey=null;this._load();
  }
  set hass(hass) {const previous=this._hass?.connection;this._hass=hass;if(previous!==hass.connection)this._requestKey=null;this._load();}
  connectedCallback(){this._render();this._load();}
  getCardSize(){return Math.max(2,Math.min(12,(this._config?.count||3)*2));}
  async _load(){
    if(!this.isConnected||!this._hass||!this._config)return;
    const cfg=this._config,key=JSON.stringify([cfg.count,cfg.content_type,cfg.entry_id||""]);
    if(this._requestKey===key&&this._items){this._render();return;}
    if(this._pendingKey===key)return;
    this._pendingKey=key;const generation=(this._generation||0)+1;this._generation=generation;
    try{
      const command={type:"fskintra/get_news",limit:cfg.count,content_type:cfg.content_type};
      if(cfg.entry_id)command.entry_id=cfg.entry_id;
      const result=await this._hass.callWS(command);
      if(generation!==this._generation)return;
      this._items=Array.isArray(result?.messages)?result.messages:[];this._error=null;this._requestKey=key;
    }catch(error){if(generation!==this._generation)return;this._error=String(error?.message||error);this._requestKey=null;}
    finally{if(generation===this._generation){this._pendingKey=null;this._render();}}
  }
  _render(){
    if(!this.isConnected||!this._config)return;
    if(!this._root){const shadow=this.attachShadow({mode:"open"});shadow.innerHTML=`<style>:host{display:block}ha-card{display:block}.wrap{padding:16px}h2{font-size:1.15rem;margin:0 0 14px}article{padding:12px 0;border-top:1px solid var(--divider-color,#ddd)}h3{font-size:1rem;margin:0 0 6px}.meta{font-size:.82rem;color:var(--secondary-text-color,#666);margin-bottom:8px}.text{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.45}</style><ha-card><div class="wrap"><h2></h2><div id="items" aria-live="polite"></div></div></ha-card>`;this._root=shadow;}
    this._root.querySelector("h2").textContent=this._config.title||"Nyt fra skolen";
    const container=this._root.querySelector("#items");container.replaceChildren();
    if(this._error||!this._items||!this._items.length){const p=document.createElement("p");p.textContent=this._error?`Could not load news: ${this._error}`:!this._items?"Loading news…":"No announcements available.";container.append(p);return;}
    for(const item of this._items){
      const article=document.createElement("article"),title=document.createElement("h3");title.textContent=item.title||"Untitled";article.append(title);
      const meta=[];if(this._config.show_sender&&item.sender)meta.push(item.sender);if(this._config.show_date&&item.date)meta.push(item.date);
      if(this._config.show_children&&Array.isArray(item.children))meta.push(item.children.join(", "));
      if(meta.filter(Boolean).length){const line=document.createElement("div");line.className="meta";line.textContent=meta.filter(Boolean).join(" · ");article.append(line);}
      if(this._config.show_text){const text=document.createElement("div");text.className="text";text.textContent=item.text||"No text available.";article.append(text);}
      container.append(article);
    }
  }
}
class ForaeldreintraNewsCardEditor extends HTMLElement {
  setConfig(config){this._config={...ForaeldreintraNewsCard.getStubConfig(),...config};this._render();}
  set hass(hass){this._hass=hass;}
  _update(key,value){this._config={...this._config,[key]:value};this.dispatchEvent(new CustomEvent("config-changed",{detail:{config:this._config},bubbles:true,composed:true}));}
  _render(){
    if(!this._config)return;if(!this.shadowRoot)this.attachShadow({mode:"open"});const root=this.shadowRoot;root.replaceChildren();
    const style=document.createElement("style");style.textContent=`:host{display:block}.field{display:flex;flex-direction:column;gap:5px;margin:12px 0}input,select{box-sizing:border-box;width:100%;padding:9px;border:1px solid var(--divider-color,#aaa);border-radius:6px;background:var(--card-background-color,#fff);color:var(--primary-text-color,#222)}.check{display:flex;align-items:center;gap:10px;margin:12px 0}.check input{width:auto}`;root.append(style);
    const field=(label,key,type,options)=>{const wrapper=document.createElement("div");wrapper.className="field";const lab=document.createElement("label");lab.textContent=label;let input;
      if(type==="select"){input=document.createElement("select");for(const [value,name] of options){const option=document.createElement("option");option.value=value;option.textContent=name;input.append(option);}}
      else{input=document.createElement("input");input.type=type;if(type==="number"){input.min="1";input.max="20";input.step="1";}}
      input.value=this._config[key]??"";input.addEventListener("change",()=>{let value=input.value;if(type==="number"){const n=Number(value);value=Number.isFinite(n)?Math.max(1,Math.min(20,Math.floor(n))):3;input.value=value;}this._update(key,value);});wrapper.append(lab,input);root.append(wrapper);};
    field("Card title","title","text");field("Number of announcements (1–20)","count","number");field("Content type","content_type","select",FSK_TYPES);
    for(const [key,label] of [["show_sender","Show sender"],["show_date","Show date"],["show_children","Show children"],["show_text","Show full text"]]){const row=document.createElement("label");row.className="check";const input=document.createElement("input");input.type="checkbox";input.checked=this._config[key]!==false;input.addEventListener("change",()=>this._update(key,input.checked));row.append(input,document.createTextNode(label));root.append(row);}
  }
}
if(!customElements.get("foraeldreintra-news-card"))customElements.define("foraeldreintra-news-card",ForaeldreintraNewsCard);
if(!customElements.get("foraeldreintra-news-card-editor"))customElements.define("foraeldreintra-news-card-editor",ForaeldreintraNewsCardEditor);
window.customCards=window.customCards||[];
if(!window.customCards.some(card=>card.type==="foraeldreintra-news-card"))window.customCards.push({type:"foraeldreintra-news-card",name:"ForældreIntra News",description:"School announcements with visual configuration",preview:true});
