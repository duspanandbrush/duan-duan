"""Assemble the complete continuous history recording using the approved Azure voices."""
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
ids=['3.7','3.5','3.6','3.3','3.4','3.2']
labels=[('第一部分，早期英国。','早期英国','Early Britain'),
        ('第二部分，中世纪。','中世纪','The Middle Ages'),
        ('第三部分，都铎与斯图亚特王朝。','都铎与斯图亚特王朝','The Tudors and Stuarts'),
        ('第四部分，全球强国。','全球强国','A Global Power'),
        ('第五部分，二十世纪。','二十世纪','The 20th Century'),
        ('第六部分，一九四五年以来的英国。','1945年以来的英国','Britain Since 1945')]
assert not any(t.get('completeHistory') for t in tracks)
sources=[next(t for t in tracks if t['id']=='story-'+id) for id in ids]
target=out/'complete-british-history.mp3'
chapters=[];transcript=[];durations=[];checks={}
def fmt(s):return f'{round(s)//60}:{round(s)%60:02d}'
with tempfile.TemporaryDirectory() as work:
    temp=pathlib.Path(work)
    files=[]
    for i,(track,(spoken,zh,en)) in enumerate(zip(sources,labels)):
        original=out/track['file']
        d=probe(original)
        assert abs(d-track['seconds'])<1
        checks[original.name]=hashlib.sha256(original.read_bytes()).hexdigest()
        chapter={'id':ids[i],'zh':zh,'en':en,'startSeconds':round(sum(durations),3),'timestamp':fmt(sum(durations))}
        heading=temp/f'heading-{i}.mp3'
        heading_seconds=render({'text':spoken+' |'+en+'|。'},heading)
        chapter.update({'headingSeconds':round(heading_seconds,3),'narrationSeconds':round(d,3)})
        chapters.append(chapter)
        transcript.extend([zh+' · '+en,*track['transcript']])
        part=temp/f'chapter-{i}.mp3'
        part.symlink_to(original.resolve())
        files.extend([heading.name,part.name])
        durations.extend([heading_seconds,d])
        print(f'PASS heading and chapter {i+1} {en}: {fmt(sum(durations))}',flush=True)
    listing=temp/'concat.txt'
    listing.write_text(''.join(f"file '{name}'\n" for name in files))
    subprocess.run(['ffmpeg','-v','error','-xerror','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy',str(target)],check=True)
seconds=probe(target)
assert 4900<seconds<5100 and abs(seconds-sum(durations))<4
assert 50_000_000<target.stat().st_size<99_000_000
for name,digest in checks.items():assert hashlib.sha256((out/name).read_bytes()).hexdigest()==digest
track={'id':'story-complete-history','zh':'英国历史全程 · 连续听','en':'Complete British history · continuous listening','section':'History','handbookTopics':[],'file':target.name,'src':'./audio/azure-story-v1/'+target.name,'duration':fmt(seconds),'seconds':round(seconds,3),'handbookNarration':True,'completeHistory':True,'chapters':chapters,'voice':'Azure Xiaoxiao Multilingual + Sonia (UK)','sourcePages':sorted({p for t in sources for p in t['sourcePages']}),'transcript':transcript}
report={'track':track,'sourceTracks':checks,'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'validation':'All original narrations reused unchanged; spoken bilingual headings; single continuous MP3 decoded without errors.'}
(out/'complete-british-history.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
new=html[:start]+json.dumps([track,*tracks],ensure_ascii=False,separators=(',',':')).replace('</','<\\/')+html[end:]
anchor="function home(){reset();"
assert new.count(anchor)==1
new=new.replace(anchor,"function completeHistoryView(){reset();header(home);const s=section();s.append(nodes('h2','','英国历史全程 · Complete British history'),nodes('p','en','从早期英国到现代英国，一次连续播放 · All six periods in order, without stopping.'));sectionAudio(null,s,LISTENING_TRACKS.filter(t=>t.completeHistory));}\n"+anchor,1)
anchor="const grid=nodes('div','handbook-grid');\n for(const t of g.topics)"
assert new.count(anchor)==1
new=new.replace(anchor,"if(g.topics.some(t=>t[0]==='3.7')){const full=LISTENING_TRACKS.find(t=>t.completeHistory);if(full){const b=btn('',completeHistoryView,'topic-button wide complete-history-tile');b.dataset.completeHistory='true';b.append(nodes('strong','','🔊 英国历史全程 · Complete British history'),nodes('small','','连续播放 · '+full.duration));group.append(b)}}const grid=nodes('div','handbook-grid');\n for(const t of g.topics)",1)
anchor="if(track.handbookNarration)card.append(nodes('p','small muted','按教材顺序完整讲解 · Handbook section in order'));"
assert new.count(anchor)==1
new=new.replace(anchor,"if(track.handbookNarration)card.append(nodes('p','small muted',track.completeHistory?'按历史时期连续讲解 · Six periods in chronological order':'按教材顺序完整讲解 · Handbook section in order'));",1)
anchor="  card.append(player);\n  const a=nodes('a','audio-download'"
assert new.count(anchor)==1
new=new.replace(anchor,"  card.append(player);\n  if(track.chapters){const nav=nodes('div','history-chapter-nav');nav.append(nodes('h4','','章节 · Chapters'));for(const chapter of track.chapters){const jump=btn(chapter.timestamp+'　'+chapter.zh+' · '+chapter.en,()=>{player.currentTime=chapter.startSeconds;player.play().catch(()=>{});},'topic-button wide history-chapter-jump');jump.dataset.startSeconds=chapter.startSeconds;nav.append(jump)}card.append(nav)}\n  const a=nodes('a','audio-download'",1)
anchor="</style></head>"
assert new.count(anchor)==1
new=new.replace(anchor,"#learning .complete-history-tile{display:block;width:100%;margin:0 0 10px;background:#ffedac;border-color:#d6ae42;text-align:left} #learning .complete-history-tile strong{display:block} #learning .history-chapter-nav{margin:14px 0} #learning .history-chapter-nav h4{margin:0 0 8px} #learning .history-chapter-jump{text-align:left;margin:4px 0;white-space:normal;overflow-wrap:anywhere}\n"+anchor,1)
assert const(new,'LISTENING_TRACKS')[0][1:]==tracks
for name in ['COURSE','KNOWLEDGE','LESSON_AUDIO']:assert const(new,name)[0]==const(html,name)[0]
for k in ['woxing_learning_v1','woxing_courses_v2','lazycow_handbook_beta_v1','woxing_english_voice_v1']:assert new.count(k)==html.count(k)
for s in re.findall(r'<script\b[^>]*>(.*?)</script>',new,re.S|re.I):
    if s.strip():
        with tempfile.NamedTemporaryFile(suffix='.js',mode='w',encoding='utf-8') as f:
            f.write(s);f.flush();subprocess.run(['node','--check',f.name],check=True)
htmlpath.write_text(new,encoding='utf-8')
print('PASS complete continuous history: '+fmt(seconds),flush=True)
