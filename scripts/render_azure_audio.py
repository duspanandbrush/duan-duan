"""Generate approved-voice MP3s and stage a verified candidate, never publish directly."""
import argparse, collections, hashlib, json, os, pathlib, re, subprocess, time
import urllib.request, urllib.error, xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

parser=argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='Validate inputs, SSML and HTML only; do not call Azure')
parser.add_argument('--root', default='.')
args=parser.parse_args()
root=pathlib.Path(args.root).resolve()
html_path=root/'index.html'
html=html_path.read_text(encoding='utf-8')
plan=json.loads((root/'scripts/azure-audio-plan-v1.json').read_text(encoding='utf-8'))
out=root/'audio/azure-v1'
out.mkdir(parents=True,exist_ok=True)
zh,en=plan['voices']['zh'],plan['voices']['en']
assert (zh,en)==('zh-CN-XiaoxiaoMultilingualNeural','en-GB-SoniaNeural')
def read_const(name):
    start=html.index('const '+name+'=')+len('const '+name+'=')
    value, length=json.JSONDecoder().raw_decode(html[start:])
    return value,start,start+length
lessons,_,_=read_const('COURSE')
knowledge,_,_=read_const('KNOWLEDGE')
old_tracks,start,end=read_const('LISTENING_TRACKS')
cardmap={c['id']:c for c in knowledge}
assert [x['id'] for x in plan['lessons']]==[x['id'] for x in lessons]
assert [x['id'] for x in plan['overview']]==[x['id'] for x in old_tracks]
for l,p in zip(lessons,plan['lessons']):
    assert l['cards']==p['cardIds']
    assert all(cardmap[i]['verification']!='current-rule' for i in p['cardIds'])
    assert sorted({cardmap[i]['page'] for i in p['cardIds']})==p['sourcePages']
tracks=plan['overview']+plan['lessons']
assert len({t['file'] for t in tracks})==len(tracks)==118
assert all(re.fullmatch(r'[A-Za-z0-9_-]+\.mp3', t['file']) for t in tracks)
assert len({i for l in plan['lessons'] for i in l['cardIds']})==498

# Explicit English spans are marked by |...|. Also detect embedded Latin words in Chinese.
latin=re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[ .’'/-]+[A-Za-z0-9]+)*")
def segments(script):
    parts=script.split('|')
    assert len(parts)%2==1, 'Unpaired English marker'
    result=[]
    def add(v,s):
        s=re.sub(r'\s+',' ',s).strip()
        if not s:return
        if not re.search(r'[\w\u3400-\u9fff]',s) and result:
            result[-1][1]+=s
        elif result and result[-1][0]==v:
            result[-1][1]+=' '+s
        else:result.append([v,s])
    for i,part in enumerate(parts):
        if i%2: add(en,part);continue
        pos=0
        for m in latin.finditer(part):
            add(zh,part[pos:m.start()]);add(en,m.group());pos=m.end()
        add(zh,part[pos:])
    assert result and {v for v,_ in result}=={zh,en}
    return result
def ssml_for(seg):
    body=''.join(f'<voice name="{v}"><prosody rate="-8%">{escape(s)}</prosody><break time="250ms"/></voice>' for v,s in seg)
    value='<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-CN">'+body+'</speak>'
    ET.fromstring(value)
    assert len(seg)<=50 and len(value.encode('utf-8'))<64000
    return value.encode('utf-8')
batches={t['id']:segments(t['script']) for t in tracks}
requests={i:ssml_for(s) for i,s in batches.items()}
# Conservative ceiling; two billable characters per Chinese character plus headroom.
estimated=sum(len(s)*2 for seg in batches.values() for _,s in seg)
assert estimated<150000, f'Batch too large: {estimated}'
print(f'Input validated: {len(tracks)} MP3s, conservative character budget {estimated}',flush=True)
key=os.environ.get('SPEECH_KEY','')
region=os.environ.get('SPEECH_REGION','').strip().lower()
if not args.dry_run and (not key or not re.fullmatch(r'[a-z0-9]+',region)):
    raise SystemExit('Missing Azure Speech Actions secrets')
last_request=0.0
def render(t,path):
    global last_request
    payload=requests[t['id']]
    for attempt in range(4):
        time.sleep(max(0,3.5-(time.monotonic()-last_request)))
        last_request=time.monotonic()
        req=urllib.request.Request(f'https://{region}.tts.speech.microsoft.com/cognitiveservices/v1',
            data=payload,headers={'Ocp-Apim-Subscription-Key':key,'Content-Type':'application/ssml+xml',
            'X-Microsoft-OutputFormat':'audio-24khz-96kbitrate-mono-mp3','User-Agent':'I-Can-Azure-Courses'},method='POST')
        try:
            with urllib.request.urlopen(req,timeout=120) as response: data=response.read()
            if len(data)<1000 or not (data.startswith(b'ID3') or (data[0]==255 and data[1]&224==224)):
                raise RuntimeError('Invalid MP3 response')
            path.write_bytes(data);return
        except urllib.error.HTTPError as exc:
            if exc.code not in (429,500,502,503,504) or attempt==3:
                raise RuntimeError(f'Azure HTTP {exc.code} on {t["id"]}') from None
            time.sleep(15*(attempt+1))
        except (TimeoutError, urllib.error.URLError):
            if attempt==3:raise RuntimeError(f'Azure connection failed on {t["id"]}') from None
            time.sleep(10*(attempt+1))
def probe(path):
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    streams=info['streams']
    assert len(streams)==1 and streams[0]['codec_name']=='mp3'
    seconds=float(info['format']['duration'])
    assert seconds>2 and path.stat().st_size<90_000_000
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(path),'-f','null','-'],check=True)
    return seconds
def fmt(seconds):
    value=round(seconds);return f'{value//60}:{value%60:02d}'
def meta(t,seconds):
    t={k:v for k,v in t.items() if k!='script'}
    t.update(src='./audio/azure-v1/'+t['file'], duration=fmt(seconds), seconds=round(seconds,3),
             voice='Azure Xiaoxiao Multilingual + Sonia (UK)', speechReview='Voice sample approved; individual tracks not human-audited')
    return t
overview=[]; lesson_audio={}; report=[]
for i,t in enumerate(tracks,1):
    path=out/t['file']
    if args.dry_run: seconds=60.0
    else:
        render(t,path);seconds=probe(path)
        assert seconds<600, 'Single synthesis exceeded limit'
        report.append({'id':t['id'],'file':t['file'],'seconds':round(seconds,3),'bytes':path.stat().st_size,
                       'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    entry=meta(t,seconds)
    entry['transcript']=[p.replace('|','') for p in t['script'].splitlines() if p]
    if t['kind']=='overview':
        entry['overview']=True;entry['partial']=True
        overview.append(entry)
    else: lesson_audio[t['id']]=entry
    print(f'{i}/{len(tracks)} {t["file"]}: {fmt(seconds)}',flush=True)
# The topic ranges match HANDBOOK in the current app. Full-track MP3s are concatenated
# from individual recordings; no additional cloud synthesis, no looping or double intro.
ranges=[
('1.2','成为永久居民','Becoming a permanent resident',5,5),('1.3','英国的价值观与原则','The values and principles of the UK',4,6),('1.4','参加英国生活知识考试','Taking the Life in the UK test',7,7),
('2.2','英国是什么？','What is the UK?',8,9),('3.7','早期英国','Early Britain',39,42),('3.5','中世纪','The Middle Ages',27,31),('3.6','都铎与斯图亚特王朝','The Tudors and Stuarts',32,38),('3.3','全球强国','A global power',16,22),('3.4','20世纪','The 20th century',23,26),('3.2','1945年以来的英国','Britain since 1945',11,15),
('4.2','艺术与文化','Arts and culture',44,50),('4.3','习俗与传统','Customs and traditions',51,53),('4.4','休闲','Leisure',54,58),('4.5','名胜古迹','Places of interest',59,61),('4.6','宗教','Religion',62,63),('4.7','体育','Sport',64,67),('4.8','今日英国','The UK today',68,71),
('5.2','英国民主制度的发展','The development of British democracy',73,73),('5.3','英国宪法','The British constitution',74,78),('5.4','基本原则','Fundamental principles',79,81),('5.5','尊重法律','Respecting the law',82,85),('5.6','政府','The government',86,89),('5.7','英国与国际机构','The UK and international institutions',90,92),('5.8','你在社区中的角色','Your role in the community',93,95)]
continuous=[]
for topic,cn,eng,a,b in ranges:
    items=[l for l in plan['lessons'] if any(a<=p<=b and (topic!='1.3' or p!=5) for p in l['sourcePages'])]
    if not items:continue
    file='topic-'+topic.replace('.','-')+'.mp3'
    ids=[x['id'] for x in items]
    dur=sum(lesson_audio[i]['seconds'] for i in ids)
    path=out/file
    if not args.dry_run:
        listing=out/'concat-list.txt'
        listing.write_text(''.join("file '"+x['file']+"'\n" for x in items),encoding='utf-8')
        subprocess.run(['ffmpeg','-v','error','-xerror','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy',str(path)],check=True)
        listing.unlink()
        seconds=probe(path)
        assert abs(seconds-dur)<max(2,len(items)*0.2),(topic,seconds,dur)
        dur=seconds
        report.append({'id':'topic-'+topic,'file':file,'seconds':round(dur,3),'bytes':path.stat().st_size,
                       'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    continuous.append(meta({'id':'topic-'+topic,'kind':'continuous','file':file,'zh':cn+' · 连续听课','en':eng+' · continuous lessons',
        'handbookTopics':[topic],'continuous':True,'lessonIds':ids,
        'sourcePages':sorted({p for l in items for p in l['sourcePages']}),
        'sourceDraftCount':sum(l['sourceDraftCount'] for l in items)},dur))
assert len(continuous)==24
# Patch the checked-in app surgically. Do not touch course data, quiz logic or localStorage keys.
def js(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
new=html[:start]+js(continuous+overview)+html[end:]
marker='const LISTENING_TRACKS='
pos=new.index(marker)
new=new[:pos]+'const LESSON_AUDIO='+js(lesson_audio)+';\n'+new[pos:]
def once(old,replacement):
    global new
    assert new.count(old)==1, f'Expected one existing UI anchor: {old[:80]}'
    new=new.replace(old,replacement,1)
once("if(track.overview)card.append", "if(track.continuous)card.append(nodes('p','small muted','连续播放 '+track.lessonIds.length+' 个现有小课 · Plays each included lesson once'));\n  if(track.overview)card.append")
once("if(track.draft)card.append", "if(track.sourceDraftCount)card.append(nodes('p','small muted','部分教材知识点仍待复核 · Some source facts await verification'));\n  if(track.draft)card.append")
once("line(head,current.en);head.append(nodes('p','lesson-intro',current.intro));", "line(head,current.en);if(LESSON_AUDIO[current.id])sectionAudio(null,head,[LESSON_AUDIO[current.id]]);head.append(nodes('p','lesson-intro',current.intro));")
once("if(focused&&typeof focused.scrollIntoView==='function')", "if(timelineOrigin&&focused&&typeof focused.scrollIntoView==='function')")
once("b.append(nodes('small','',l.en));s.append(b)}","b.append(nodes('small','',l.en+(LESSON_AUDIO[l.id]?' · 🔊 '+LESSON_AUDIO[l.id].duration:'')));s.append(b)}")
once("l.en+' · '+l.cards.length+' 个知识点'","l.en+' · '+l.cards.length+' 个知识点'+(LESSON_AUDIO[l.id]?' · 🔊 '+LESSON_AUDIO[l.id].duration:'')")
once("function listen(pool){stopAudio();","function listen(pool){if(currentTrack)currentTrack.pause();stopAudio();")
# Preserve legacy progress keys and data; all modifications to the UI are narrowly scoped.
for name in ('COURSE','KNOWLEDGE'):
    old_val,_,_=read_const(name)
    begin=new.index('const '+name+'=')+len('const '+name+'=')
    assert json.JSONDecoder().raw_decode(new[begin:])[0]==old_val
for keyname in ('woxing_learning_v1','woxing_courses_v2','lazycow_handbook_beta_v1','woxing_english_voice_v1'):
    assert html.count(keyname)==new.count(keyname)
# Verify each inline script parses; browser smoke test is run separately before release.
for i,script in enumerate(re.findall(r'<script\b[^>]*>(.*?)</script>',new,re.S|re.I)):
    if script.strip():
        temp=out/f'.syntax-{i}.js';temp.write_text(script,encoding='utf-8')
        subprocess.run(['node','--check',str(temp)],check=True);temp.unlink()
html_path.write_text(new,encoding='utf-8')
register={'voices':plan['voices'],'overview':overview,'lessons':lesson_audio,'continuous':continuous,'verification':report,
          'scope':'498 existing written course facts; some source facts remain draft; no claim of full handbook coverage',
          'speechReview':'Approved voice sample only, individual spoken tracks not human-audited'}
(out/'register.json').write_text(json.dumps(register,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
if not args.dry_run:
    assert len(report)==142
    assert sum(r['bytes'] for r in report)<200_000_000
    assert all((out/r['file']).exists() for r in report)
print(f'PASS: {len(overview)} overview, {len(lesson_audio)} lesson, {len(continuous)} continuous chapter tracks; unchanged curriculum and storage keys.',flush=True)
