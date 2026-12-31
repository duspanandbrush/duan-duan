"""Render a standalone beginner history overview using the approved Azure voices."""
from concurrent.futures import ThreadPoolExecutor
import hashlib,json,os,pathlib,re,subprocess,tempfile,time,urllib.request,urllib.error
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
ROOT=pathlib.Path('.')
ZH='zh-CN-XiaoxiaoMultilingualNeural'
EN='en-GB-SoniaNeural'
def segments(text):
    chunks=text.split('|')
    assert len(chunks)%2==1 and len(chunks)<=250
    result=[]
    for i,s in enumerate(chunks):
        if not s: continue
        if i%2:
            fields=s.split('~')
            assert len(fields) in (2,3) and all(fields),fields
            result.append({'en':fields[0],'zh':fields[1],'say':fields[-1] if len(fields)==3 else fields[0]})
        else:
            assert '~' not in s
            result.append({'text':s})
    return result
def ssml(text):
    body=''
    for seg in segments(text):
        if 'en' in seg:
            body+=f'<voice name="{EN}"><prosody rate="-8%">{escape(seg["say"])}</prosody></voice>'
        elif seg['text'].strip():
            body+=f'<voice name="{ZH}"><prosody rate="-8%">{escape(seg["text"].strip())}</prosody></voice>'
    doc='<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-CN">'+body+'</speak>'
    ET.fromstring(doc)
    assert len(doc.encode())<64000 and doc.count('<voice ' )<=45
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
previous=[t for t in tracks if t.get('historyOverview')]
assert len(previous)==1 and previous[0]['file']=='history-overview.mp3'
parts=json.loads((ROOT/'scripts/history-overview-v2.json').read_text(encoding='utf-8'))['parts']
assert len(parts)==7
def blocks(text):
    # Keep every paragraph intact and stay under Azure's per-request voice-tag cap.
    result=[]; current=''
    for para in text.split('\n'):
        candidate=current+'\n'+para if current else para
        if len(segments(candidate))>45 and current:
            result.append(current);current=para
        else:current=candidate
    if current:result.append(current)
    assert '\n'.join(result)==text
    for block in result:ssml(block)
    return result
for part in parts: blocks(part['text'])
target=out/'history-overview-v2.mp3'
chapters=[];transcript=[];annotated=[];durations=[]
def fmt(s):return f'{round(s)//60}:{round(s)%60:02d}'
with tempfile.TemporaryDirectory() as work:
    temp=pathlib.Path(work)
    files=[temp/f'chapter-{i}.mp3' for i in range(len(parts))]
    def run(i):
        pieces=blocks(parts[i]['text'])
        clips=[]
        for j,block in enumerate(pieces):
            clip=temp/f'chapter-{i}-part-{j}.mp3'
            duration=render({'text':block},clip)
            clips.append(clip)
            print(f'PASS chapter {i+1}, block {j+1}/{len(pieces)}: {fmt(duration)}',flush=True)
        listing=temp/f'chapter-{i}-concat.txt'
        listing.write_text(''.join(f"file '{f.name}'\n" for f in clips))
        subprocess.run(['ffmpeg','-v','error','-xerror','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy',str(files[i])],check=True)
        seconds=probe(files[i])
        print(f'PASS chapter {i+1}: {fmt(seconds)}',flush=True)
        return seconds
    with ThreadPoolExecutor(max_workers=2) as executor:
        durations=list(executor.map(run,range(len(parts))))
    for i,part in enumerate(parts):
        beginning=sum(durations[:i])
        chapters.append({'id':str(i+1),'zh':part['zh'],'en':part['en'],'startSeconds':round(beginning,3),'timestamp':fmt(beginning)})
        heading=part['zh']+' · '+part['en']
        transcript.append(heading)
        annotated.append([{'text':heading}])
        for paragraph in part['text'].split('\n'):
            row=[{k:v for k,v in item.items() if k!='say'} for item in segments(paragraph)]
            annotated.append(row)
            transcript.append(''.join(item.get('text',item.get('en','')) for item in row))
    listing=temp/'concat.txt'
    listing.write_text(''.join(f"file '{f.name}'\n" for f in files))
    subprocess.run(['ffmpeg','-v','error','-xerror','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy',str(target)],check=True)
seconds=probe(target)
assert 780<seconds<2100 and abs(seconds-sum(durations))<5
track={**previous[0],'zh':'英国历史故事 · 英文考点试听版','en':'The story of Britain · English-first edition','file':target.name,'src':'./audio/azure-story-v1/'+target.name,'duration':fmt(seconds),'seconds':round(seconds,3),'chapters':chapters,'transcript':transcript,'annotatedTranscript':annotated,'historyOverviewRevision':2}
count=sum('en' in item for row in annotated for item in row)
assert count>=100
report={'track':track,'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'annotatedTermOccurrences':count,'validation':'Seven ordered chapters; all English term occurrences annotated in writing only; single MP3 decoded successfully; original overview retained; not exhaustive.'}
(out/'history-overview-v2.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
newtracks=[track if t.get('historyOverview') else t for t in tracks]
new=html[:start]+json.dumps(newtracks,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')+html[end:]
def replace(a,b):
    global new
    assert new.count(a)==1,a
    new=new.replace(a,b,1)
replace("独立故事试听版：先建立历史框架，详细考试知识见各章节。","英文考点试听版：英文名称直接朗读，中文注释只在讲稿中显示。先建立历史框架，详细考试知识见各章节。")
replace("if(track.transcript){const d=nodes('details','audio-transcript');d.append(nodes('summary','','讲稿 · Transcript'),...track.transcript.map(x=>nodes('p','cn',x)));card.append(d)}", """if(track.transcript){const d=nodes('details','audio-transcript');d.append(nodes('summary','','讲稿 · Transcript'));if(track.annotatedTranscript){d.append(nodes('p','small muted','英文为考试记忆词，括号内中文仅供阅读。'));for(const row of track.annotatedTranscript){const p=nodes('p','cn');for(const seg of row){if(seg.en){p.append(nodes('strong','history-term-en',seg.en),nodes('span','history-term-note','（'+seg.zh+'）'))}else p.append(document.createTextNode(seg.text))}d.append(p)}}else d.append(...track.transcript.map(x=>nodes('p','cn',x)));card.append(d)}""")
replace("</style></head>","#learning .history-term-en{color:#63400c;overflow-wrap:anywhere} #learning .history-term-note{font-size:.78em;font-weight:normal;color:#776750;overflow-wrap:anywhere}\n</style></head>")
assert [t for t in const(new,'LISTENING_TRACKS')[0] if not t.get('historyOverview')]==[t for t in tracks if not t.get('historyOverview')]
for name in ['COURSE','KNOWLEDGE','LESSON_AUDIO']:assert const(new,name)[0]==const(html,name)[0]
for k in ['woxing_learning_v1','woxing_courses_v2','lazycow_handbook_beta_v1','woxing_english_voice_v1']:assert new.count(k)==html.count(k)
for s in re.findall(r'<script\b[^>]*>(.*?)</script>',new,re.S|re.I):
    if s.strip():
        with tempfile.NamedTemporaryFile(suffix='.js',mode='w',encoding='utf-8') as f:
            f.write(s);f.flush();subprocess.run(['node','--check',f.name],check=True)
htmlpath.write_text(new,encoding='utf-8')
print('PASS revised history story: '+fmt(seconds)+'; '+str(count)+' annotated terms',flush=True)
