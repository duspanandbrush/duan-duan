"""Render a standalone beginner history overview using the approved Azure voices."""
import hashlib,json,os,pathlib,re,subprocess,tempfile,time,urllib.request,urllib.error
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
ROOT=pathlib.Path('.')
ZH='zh-CN-XiaoxiaoMultilingualNeural'
EN='en-GB-SoniaNeural'
def ssml(text):
    chunks=text.split('|')
    assert len(chunks)%2==1 and len(chunks)<=50
    body=''.join(f'<voice name="{EN if i%2 else ZH}"><prosody rate="-8%">{escape(s.strip())}</prosody></voice>' for i,s in enumerate(chunks) if s.strip())
    doc='<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-CN">'+body+'</speak>'
    ET.fromstring(doc)
    assert len(doc.encode())<64000
    return doc.encode()
def probe(path):
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    assert len(info['streams'])==1 and info['streams'][0]['codec_name']=='mp3'
    dur=float(info['format']['duration'])
    assert dur>3
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(path),'-f','null','-'],check=True)
    return dur
def render(part,path):
    key=os.environ['SPEECH_KEY'];region=os.environ['SPEECH_REGION'].strip().lower()
    assert key and re.fullmatch('[a-z0-9]+',region)
    for attempt in range(4):
        time.sleep(3.5)
        req=urllib.request.Request(f'https://{region}.tts.speech.microsoft.com/cognitiveservices/v1',data=ssml(part['text']),headers={'Ocp-Apim-Subscription-Key':key,'Content-Type':'application/ssml+xml','X-Microsoft-OutputFormat':'audio-24khz-96kbitrate-mono-mp3','User-Agent':'I-Can-History-Narrative'},method='POST')
        try:
            with urllib.request.urlopen(req,timeout=120) as r: data=r.read()
            assert len(data)>1000 and (data.startswith(b'ID3') or (data[0]==255 and data[1]&224==224))
            path.write_bytes(data)
            return probe(path)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429,500,502,503,504) or attempt==3:raise RuntimeError(f'Azure HTTP {exc.code}') from None
            time.sleep(15*(attempt+1))
        except (TimeoutError,urllib.error.URLError):
            if attempt==3:raise RuntimeError('Azure connection failed') from None
            time.sleep(10*(attempt+1))
def const(html,name):
    pos=html.index('const '+name+'=')+len('const '+name+'=')
    val,n=json.JSONDecoder().raw_decode(html[pos:])
    return val,pos,pos+n

out=ROOT/'audio/azure-story-v1'
htmlpath=ROOT/'index.html'
html=htmlpath.read_text(encoding='utf-8')
tracks,start,end=const(html,'LISTENING_TRACKS')
assert not any(t.get('historyOverview') for t in tracks)
parts=json.loads((ROOT/'scripts/history-overview-v1.json').read_text(encoding='utf-8'))['parts']
target=out/'history-overview.mp3'
chapters=[];transcript=[];durations=[]
def fmt(s):return f'{round(s)//60}:{round(s)%60:02d}'
with tempfile.TemporaryDirectory() as work:
    temp=pathlib.Path(work)
    files=[]
    for i,part in enumerate(parts):
        chapters.append({'id':str(i+1),'zh':part['zh'],'en':part['en'],'startSeconds':round(sum(durations),3),'timestamp':fmt(sum(durations))})
        f=temp/f'chapter-{i}.mp3'
        seconds=render(part,f)
        durations.append(seconds)
        files.append(f.name)
        transcript.append(part['zh']+' · '+part['en'])
        transcript.extend([p.replace('|','') for p in part['text'].split('\n')])
        print(f'PASS chapter {i+1}: {fmt(seconds)}; total {fmt(sum(durations))}',flush=True)
    listing=temp/'concat.txt'
    listing.write_text(''.join(f"file '{name}'\n" for name in files))
    subprocess.run(['ffmpeg','-v','error','-xerror','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy',str(target)],check=True)
seconds=probe(target)
assert 900<seconds<2100 and abs(seconds-sum(durations))<5
track={'id':'story-history-overview','zh':'英国历史故事 · 零基础入门试听','en':'The story of Britain · beginner edition','section':'History','handbookTopics':[],'file':target.name,'src':'./audio/azure-story-v1/'+target.name,'duration':fmt(seconds),'seconds':round(seconds,3),'historyOverview':True,'chapters':chapters,'voice':'Azure Xiaoxiao Multilingual + Sonia (UK)','sourcePages':list(range(11,43)),'transcript':transcript}
report={'track':track,'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'validation':'Seven ordered chapters; independent original overview; single MP3 decoded successfully; not exhaustive.'}
(out/'history-overview.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
new=html[:start]+json.dumps([track,*tracks],ensure_ascii=False,separators=(',',':')).replace('</','<\\/')+html[end:]
def replace(a,b):
    global new
    assert new.count(a)==1,a
    new=new.replace(a,b,1)
replace("function completeHistoryView(){","function historyOverviewView(){reset();header(home);const s=section();s.append(nodes('h2','','英国历史故事 · Start here'),nodes('p','cn','先听懂整个故事，再按章节记忆考试知识点。'));sectionAudio(null,s,LISTENING_TRACKS.filter(t=>t.historyOverview));}\nfunction completeHistoryView(){")
replace("if(g.topics.some(t=>t[0]==='3.7')){const full=", "if(g.topics.some(t=>t[0]==='3.7')){const overview=LISTENING_TRACKS.find(t=>t.historyOverview);if(overview){const b=btn('',historyOverviewView,'topic-button wide complete-history-tile history-overview-tile');b.dataset.historyOverview='true';b.append(nodes('strong','','🔊 先听故事：英国历史零基础入门'),nodes('small','','The story of Britain · '+overview.duration));group.append(b)}const full=")
replace("nodes('small','','连续播放 · '+full.duration)","nodes('small','','详细版 · '+full.duration)")
replace("  if(track.overview)card.append", "  if(track.historyOverview)card.append(nodes('p','small muted','独立故事试听版：先建立历史框架，详细考试知识见各章节。'));\n  if(track.overview)card.append")
replace("  card.append(player);\n  if(track.chapters)", """  card.append(player);
  const transport=nodes('div','audio-transport');
  const seek=delta=>{if(Number.isFinite(player.duration))player.currentTime=Math.max(0,Math.min(player.duration,player.currentTime+delta))};
  const back=btn('↶ 10秒',()=>seek(-10),'btn audio-back10');
  const toggle=btn('▶ 播放',()=>{if(player.paused)player.play().catch(()=>{});else player.pause()},'btn audio-toggle');
  const forward=btn('10秒 ↷',()=>seek(10),'btn audio-forward10');
  back.setAttribute('aria-label','后退10秒 · Back 10 seconds');forward.setAttribute('aria-label','前进10秒 · Forward 10 seconds');
  back.disabled=forward.disabled=true;
  const sync=()=>{toggle.textContent=player.paused?'▶ 播放':'Ⅱ 暂停';toggle.setAttribute('aria-label',player.paused?'播放 · Play':'暂停 · Pause');back.disabled=forward.disabled=!Number.isFinite(player.duration)};
  for(const event of ['loadedmetadata','durationchange','play','pause','ended','emptied'])player.addEventListener(event,sync);
  transport.append(back,toggle,forward);card.append(transport);
  if(track.chapters)""")
replace("</style></head>","#learning .audio-transport{display:grid;grid-template-columns:1fr 1.25fr 1fr;gap:8px;margin:10px 0 14px} #learning .audio-transport .btn{min-width:0;min-height:48px;padding:8px 4px;font-size:16px;white-space:normal} #learning .audio-toggle{background:#3a2919;color:white} #learning .audio-transport button:disabled{opacity:.5} #learning .history-overview-tile{background:#ffdc58;border-color:#b48c26}\n</style></head>")
assert const(new,'LISTENING_TRACKS')[0][1:]==tracks
for name in ['COURSE','KNOWLEDGE','LESSON_AUDIO']:assert const(new,name)[0]==const(html,name)[0]
for k in ['woxing_learning_v1','woxing_courses_v2','lazycow_handbook_beta_v1','woxing_english_voice_v1']:assert new.count(k)==html.count(k)
for s in re.findall(r'<script\b[^>]*>(.*?)</script>',new,re.S|re.I):
    if s.strip():
        with tempfile.NamedTemporaryFile(suffix='.js',mode='w',encoding='utf-8') as f:
            f.write(s);f.flush();subprocess.run(['node','--check',f.name],check=True)
htmlpath.write_text(new,encoding='utf-8')
print('PASS beginner history story: '+fmt(seconds),flush=True)
