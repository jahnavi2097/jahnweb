import json,re,os,sys,collections
src,out=sys.argv[1],sys.argv[2]
d=json.load(open(src))
FIELDS={'Geom.':'geometry','Zoöl.':'zoology','Zool.':'zoology','Bot.':'botany','Mus.':'music','Naut.':'nautical','Law':'law','Arch.':'architecture','Chem.':'chemistry','Med.':'medicine','Mech.':'mechanics','Mach.':'machinery','Astron.':'astronomy','Her.':'heraldry','Fort.':'fortification','Math.':'mathematics','Physics':'physics','Anat.':'anatomy','Theol.':'theology','Script.':'scripture','Mil.':'military','Eccl.':'church','Print.':'printing','Agric.':'farming','Paint.':'painting','Gram.':'grammar','Rhet.':'rhetoric','Logic':'logic','Philos.':'philosophy','Geol.':'geology','Min.':'mineralogy','Elec.':'electricity','Physiol.':'physiology','Com.':'commerce','Arith.':'arithmetic','Biol.':'biology','Opt.':'optics','Falconry':'falconry','Hort.':'gardening','Pros.':'poetry','Myth.':'mythology','Cookery':'cooking','Sport.':'sport','Mining':'mining','Zoöl. & Bot.':'zoology and botany','Bot. & Zoöl.':'botany and zoology','Fine Arts':'fine arts','Gun.':'gunnery','Shipbuilding':'shipbuilding','Carp.':'carpentry','Engin.':'engineering','Metal.':'metallurgy','Photog.':'photography','Teleg.':'telegraphy','Pharm.':'pharmacy','Surg.':'surgery','Astrol.':'astrology','Alchem.':'alchemy','Fencing':'fencing','Weaving':'weaving','Card Playing':'cards','Biblical':'Bible','Bibl.':'Bible','Feud. Law':'feudal law','Old Law':'old law','Rom. Antiq.':'Roman history','Gr. Antiq.':'Greek history','Antiq.':'antiquity','Eng. Hist.':'English history','Hist.':'history','Manuf.':'manufacturing','Dyeing':'dyeing','Bookbinding':'bookbinding','Steam Engin.':'steam engines','Masonry':'masonry','Arch':'architecture'}
TAGS={'Obs.':'obsolete','R.':'rare','Rare':'rare','Poetic':'poetic','Colloq.':'colloquial','Archaic':'archaic','Prov. Eng.':'regional English','Local, U.S.':'local US','U.S.':'US','Eng.':'British','Slang':'slang','Vulgar':'vulgar','Low':'informal','Humorous':'humorous','Scot.':'Scottish','Obsolescent':'going out of use'}
AUTH=re.compile(r"^(?:(?:Sir|Bp\.|Dr\.|Lord|Mrs\.|Lady|Abp\.|Prof\.|Gov\.|Capt\.|Sir W\.|St\.)\s)?(?:[A-Z]\.\s?){0,3}(?:[A-Z][a-zäöüéèçA-Z'’-]+\.?\s?){1,3}$")
BIB=re.compile(r"^(?:[12] )?[A-Z][a-z]+\.? [ivxlc]+\. \d+(?:, \d+)?\.$")
def is_author(s):
    s=s.strip()
    if BIB.match(s):return True
    if s.rstrip('.') in ('Cf','See','Hence','Syn','Note','Also','Ib','Id'):return False
    if not s.endswith('.') or len(s)>32 or len(s)<3:return False
    if s.count(' ')>4:return False
    return bool(AUTH.match(s)) and not re.search(r'\b(See|The|A|An|In|Of|As|To|It|Hence)\b',s)
SENT=re.compile(r'(?<=[.!?"”])\s+(?=[A-Z"“])')
def tags_of(t):
    tg=[];
    def f(m):
        for part in re.split(r'\s+or\s+|,\s*',m.group(1)):
            p=part.strip()
            if p in TAGS:tg.append(TAGS[p])
        return ''
    t=re.sub(r'\[([^\]]{1,30})\]',f,t)
    return t,tg
def field_of(t):
    m=re.match(r'^\s*\(([A-Z][^()]{1,22})\)\s*',t)
    if m and m.group(1) in FIELDS:return t[m.end():],FIELDS[m.group(1)]
    return t,''
def chunks_of(t):
    t=re.sub(r'([.!?])(["“])(?=[A-Z])',r'\1 \2',t)
    t=re.sub(r'\b([A-Z])\. (?=[A-Z])','\\1\u2024 ',t)
    t=re.sub(r'\b(Bp|Abp|Dr|St|Mr|Mrs|Prof|Gov|Capt|Gen|Rev|Ch|Hist|Pref|Bk|ch|vol|bk|v|n|p|pt)\. ','\\1\u2024 ',t)
    out=[]
    for seg in re.split(r'\s+--\s+',t):
        out+= [x for x in SENT.split(seg) if x.strip()]
    return [x.strip().replace('\u2024','.') for x in out]
def stem_re(hw):
    w=hw.split()[0];return re.compile(re.escape(w[:max(3,len(w)-2)]),re.I)
def phrase_head(c,st):
    m=re.match(r'^((?:To |A |An |In |On |Of |By |At )?[A-Z][^,.;:()"]{0,50}?)(?:,| \(|\. )',c)
    if not m:return None
    h=m.group(1).strip()
    if len(h.split())>6 or not st.search(h) or h.startswith('See '):return None
    return h
def parse_sense(t,hw):
    t=t.strip()
    t,field=field_of(t)
    t,tags=tags_of(t)
    t=re.sub(r'\s*Note:.*$','',t,flags=re.S)
    cs=chunks_of(t)
    st=stem_re(hw)
    kinds=[]
    for i,c in enumerate(cs):
        if i==0:kinds.append('d')
        elif is_author(c):kinds.append('a')
        else:
            nxt=cs[i+1] if i+1<len(cs) else ''
            if phrase_head(c,st) and not is_author(nxt):kinds.append('p')
            else:kinds.append('s')
    defn=[];quotes=[];phrases=[];buf=[];cur=None
    for i,(c,k) in enumerate(zip(cs,kinds)):
        if k=='d':defn.append(c);continue
        if k=='a':
            if buf:
                q=buf[-1];early=buf[:-1];buf=[]
                if cur is None:defn+=early
                if clean_q(q) and len(q.strip('"“” '))>8:quotes.append({'q':q.strip('"“” '),'by':c.rstrip('.')})
            continue
        if k=='p':
            if buf:
                (defn if cur is None else cur['dd']).extend(buf);buf=[]
            h=phrase_head(c,st);rest=c[len(h):].lstrip(' ,.')
            rest=re.sub(r'^\(([^)]{1,22})\),?\s*',lambda m:'('+FIELDS.get(m.group(1),m.group(1))+') ',rest)
            cur={'p':h,'dd':[rest]};phrases.append(cur);continue
        # plain sentence: quote if an author comes before the next phrase
        j=i+1;to_auth=False
        while j<len(kinds):
            if kinds[j]=='a':to_auth=True;break
            if kinds[j]=='p':break
            j+=1
        if to_auth and not re.match(r'^(See|Hence|Also|Syn\.)',c):buf.append(c)
        else:(defn if cur is None else cur['dd']).append(c)
    if buf:(defn if cur is None else cur['dd']).extend(buf)
    ph=[{'p':x['p'],'d':' '.join(x['dd']).strip()[:360]} for x in phrases if ' '.join(x['dd']).strip()][:8]
    return {'d':' '.join(defn).strip(),'f':field,'g':tags,'q':quotes[:3],'p':ph}
BAD=re.compile(r'\b(negro|nigger|savage|savages|heathen|harlot|whore|slave|slaves|kill|murder)\b',re.I)
def clean_q(q):return not BAD.search(q)
def parse_entry(text,hw):
    text=text.strip()
    parts=re.split(r'(?:^|\s)(\d{1,2})\.\s',text)
    senses=[]
    if len(parts)>=3 and parts[1]=='1':
        pre=parts[0].strip()
        nums=parts[1::2];bodies=parts[2::2]
        exp=1;cur=None
        for n,b in zip(nums,bodies):
            if int(n)==exp:
                senses.append(b);exp+=1
            else:
                senses[-1]+=' '+n+'. '+b
        if pre:senses[0]=pre+' '+senses[0]
    else:
        senses=[text]
    return [parse_sense(s,hw) for s in senses[:24]]
shards=collections.defaultdict(dict)
n=0
for w,txt in d.items():
    w=w.strip().lower()
    if not re.match(r"^[a-z][a-z \-']{0,40}$",w):continue
    ents=[parse_entry(e,w) for e in re.split(r'\n\s*\n',txt) if e.strip()]
    ents=[[s for s in e if s['d'] or s['q']] for e in ents]
    ents=[e for e in ents if e]
    if not ents:continue
    shards[w[:2].replace(' ','_')][w]=ents;n+=1
os.makedirs(out,exist_ok=True)
for k,v in shards.items():
    json.dump(v,open(os.path.join(out,k+'.json'),'w'),ensure_ascii=False,separators=(',',':'))
print(n,'words',len(shards),'files')
