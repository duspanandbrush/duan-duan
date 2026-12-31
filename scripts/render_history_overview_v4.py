import os, re, time, urllib.request, urllib.error, wave, array, io, pathlib, subprocess, json, hashlib, math, sys
from xml.sax.saxutils import escape

from collections import Counter
ZH='zh-CN-XiaoxiaoMultilingualNeural'
EN='en-GB-SoniaNeural'
rate=24000
key=os.environ['SPEECH_KEY']; region=os.environ['SPEECH_REGION'].strip().lower()
assert key and re.fullmatch(r'[a-z0-9]+',region)
last=0
def render(voice, words):
    global last
    lang='en-GB' if voice==EN else 'zh-CN'
    doc=f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{lang}"><voice name="{voice}"><prosody rate="-8%">{escape(words.strip())}</prosody></voice></speak>'
    # Use the identical approved audition request first. If Azure returns an invalid
    # WAV container, use its established MP3 encoding and decode to PCM for the same edge trim.
    use_mp3=False
    for attempt in range(4):
        time.sleep(max(0,3.5-(time.monotonic()-last)))
        last=time.monotonic()
        fmt='audio-24khz-96kbitrate-mono-mp3' if use_mp3 else 'riff-24khz-16bit-mono-pcm'
        request=urllib.request.Request(f'https://{region}.tts.speech.microsoft.com/cognitiveservices/v1',data=doc.encode(),headers={'Ocp-Apim-Subscription-Key':key,'Content-Type':'application/ssml+xml','X-Microsoft-OutputFormat':fmt,'User-Agent':'I-Can-Dual-Voice-Audition'},method='POST')
        try:
            with urllib.request.urlopen(request,timeout=90) as response: data=response.read()
            if use_mp3:
                if len(data)<1000 or not (data.startswith(b'ID3') or (data[0]==255 and data[1]&224==224)):
                    raise ValueError('Invalid MP3 signature or length')
                result=subprocess.run(['ffmpeg','-v','error','-xerror','-f','mp3','-i','pipe:0','-f','s16le','-ac','1','-ar',str(rate),'pipe:1'],input=data,capture_output=True,check=True)
                pcm=result.stdout
            else:
                with wave.open(io.BytesIO(data),'rb') as w:
                    if w.getparams()[:3]!=(1,2,rate):
                        raise ValueError('Unexpected WAV audio parameters')
                    pcm=w.readframes(w.getnframes())
            if len(pcm)%2 or not 2400<=len(pcm)<=rate*2*120:
                raise ValueError('Invalid PCM length')
            samples=array.array('h',pcm)
            if sys.byteorder!='little':samples.byteswap()
            if max(map(abs,samples),default=0)<=85:
                raise ValueError('Empty or silent PCM')
            return samples
        except (wave.Error, EOFError, ValueError, subprocess.CalledProcessError) as e:
            print(f'Invalid {fmt} payload for {voice}, {len(data)} bytes: {type(e).__name__}',flush=True)
            if use_mp3 or attempt==3:
                raise RuntimeError('Speech audio payload invalid; stopped without publishing') from e
            print('Retrying this one segment in established MP3 format',flush=True)
            use_mp3=True
        except urllib.error.HTTPError as e:
            if e.code not in (429,500,502,503,504) or attempt==3:raise RuntimeError(f'Azure HTTP {e.code}') from None
            time.sleep(15*(attempt+1))
        except (TimeoutError, urllib.error.URLError):
            if attempt==3: raise RuntimeError('Azure connection failed') from None
            time.sleep(10*(attempt+1))
    raise RuntimeError('Speech failed')
def trim_edges(samples):
    # Only inspect edge silence, never delete internal phrase pauses.
    step=rate//100
    active=[]
    for i in range(0,len(samples),step):
        block=samples[i:i+step]
        if max(map(abs,block),default=0)>85:
            active.append(i)
    assert active,'empty speech'
    guard=int(rate*.055)
    a=max(0,active[0]-guard)
    b=min(len(samples),active[-1]+step+guard)
    return samples[a:b],(a+len(samples)-b)/rate

ROOT=pathlib.Path('.')
def read_const(html,name):
    start=html.index('const '+name+'=')+len('const '+name+'=')
    val,n=json.JSONDecoder().raw_decode(html[start:])
    return val,start,start+n
def fmt(s):return f'{round(s)//60}:{round(s)%60:02d}'
def parse(text):
    chunks=text.split('|')
    assert len(chunks)%2==1
    result=[]
    for i,chunk in enumerate(chunks):
        if not chunk.strip():continue
        if i%2:
            fields=chunk.split('~')
            assert len(fields) in (2,3) and all(fields),fields
            result.append((EN,fields[-1],fields[0],fields[1]))
        else:
            result.append((ZH,chunk,None,None))
    return result

htmlpath=ROOT/'index.html'
html=htmlpath.read_text(encoding='utf-8')
tracks,start,end=read_const(html,'LISTENING_TRACKS')
previous=[t for t in tracks if t.get('historyOverview')]
assert len(previous)==1 and previous[0]['file']=='history-overview-v3.mp3'
previous=previous[0]
parts=json.loads((ROOT/'scripts/history-overview-v3.json').read_text(encoding='utf-8'))['parts']
assert len(parts)==7
parsed=[parse(p['text']) for p in parts]
assert sum(v==EN for p in parsed for v,*_ in p)==217
# Verify the unchanged story and annotations before any billable synthesis.
preflight_rows=[]
preflight_text=[]
for part in parts:
    heading=part['zh']+' · '+part['en']
    preflight_rows.append([{'text':heading}])
    preflight_text.append(heading)
    for para in part['text'].split('\n'):
        row=[{'en':en,'zh':zh} if v==EN else {'text':s} for v,s,en,zh in parse(para)]
        preflight_rows.append(row)
        preflight_text.append(''.join(item.get('text',item.get('en','')) for item in row))
assert preflight_text==previous['transcript'] and preflight_rows==previous['annotatedTranscript']
key_counts=Counter((v,s.strip()) for part in parsed for v,s,*_ in part if any(c.isalnum() for c in s))
cache={}
output=array.array('h');removed=0;boundaries=[];chapters=[];transcript=[];annotated=[]
requests_used=0;spoken_segments=0;punct_only=0
prev=''
for chapter_idx,part in enumerate(parts):
    if chapter_idx:
        output.extend(array.array('h',[0])*round(rate*.35))
    beginning=len(output)/rate
    chapters.append({'id':str(chapter_idx+1),'zh':part['zh'],'en':part['en'],'startSeconds':round(beginning,3),'timestamp':fmt(beginning)})
    heading=part['zh']+' · '+part['en']
    transcript.append(heading);annotated.append([{'text':heading}])
    for para in part['text'].split('\n'):
        row=[{'en':en,'zh':zh} if v==EN else {'text':s} for v,s,en,zh in parse(para)]
        annotated.append(row);transcript.append(''.join(item.get('text',item.get('en','')) for item in row))
    for i,(voice,words,en,zh) in enumerate(parsed[chapter_idx]):
        # Five punctuation-only tokens are pauses, not speech API calls.
        words=words.strip()
        if not any(c.isalnum() for c in words):
            punct_only+=1
            prev=words
            continue
        cache_key=(voice,words)
        if cache_key in cache:clip,cut=cache[cache_key]
        else:
            clip,cut=trim_edges(render(voice,words))
            requests_used+=1
            if key_counts[cache_key]>1:cache[cache_key]=(clip,cut)
        assert len(clip)>0
        removed+=cut
        if i:
            gap=.24 if prev.endswith(('。','！','？')) else .075
            output.extend(array.array('h',[0])*round(rate*gap))
            boundaries.append({'time':round(len(output)/rate,3),'voice':voice,'gap':gap})
        output.extend(clip)
        prev=words;spoken_segments+=1
        print(f'PASS chapter {chapter_idx+1}, segment {i+1}/{len(parsed[chapter_idx])}: {voice} {len(clip)/rate:.2f}s, trimmed {cut:.2f}s',flush=True)
    print(f'PASS chapter {chapter_idx+1}, elapsed audio {fmt(len(output)/rate)}',flush=True)
assert spoken_segments+punct_only==sum(map(len,parsed))
assert requests_used==len(key_counts)
assert transcript==previous['transcript'] and annotated==previous['annotatedTranscript'],'narrative differs from approved v3'
out=ROOT/'audio/azure-story-v1'
wav=pathlib.Path('/tmp/history-v4.wav')
with wave.open(str(wav),'wb') as w:
    w.setparams((1,2,rate,0,'NONE','not compressed'));w.writeframes(output.tobytes())
target=out/'history-overview-v4.mp3'
subprocess.run(['ffmpeg','-v','error','-xerror','-y','-i',str(wav),'-codec:a','libmp3lame','-b:a','96k',str(target)],check=True)
subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(target),'-f','null','-'],check=True)
seconds=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(target)]))
assert 600<seconds<2400 and abs(seconds-len(output)/rate)<1,seconds
track={**previous,'zh':'英国历史故事 · 双语优化正式版','en':'The story of Britain · dual-voice edition','file':target.name,'src':'./audio/azure-story-v1/'+target.name,'duration':fmt(seconds),'seconds':round(seconds,3),'chapters':chapters,'historyOverviewRevision':4,'voice':'Azure Xiaoxiao Multilingual Mandarin + Sonia British English, edge-only silence trimming'}
report={'track':track,'voices':[ZH,EN],'approvedAudition':'history-dual-voice-audition.mp3','segments':spoken_segments,'synthesisRequests':requests_used,'punctuationOnlyPauses':punct_only,'edgeSilenceRemovedSeconds':round(removed,2),'boundaries':boundaries,'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'annotatedTermOccurrences':217,'validation':'All seven v3 story chapters and 217 English annotations preserved exactly; approved dual-voice edge trimming; complete MP3 decoded; prior audio retained.'}
(out/'history-overview-v4.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
newtracks=[track if t.get('historyOverview') else t for t in tracks]
new=html[:start]+json.dumps(newtracks,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')+html[end:]
old='分类提示版：中文提示人物身份、地点和事件类型，同一声音连续朗读英文考点；中文注释只在讲稿中显示。'
newlabel='双语优化正式版：普通话和英式英语分别朗读，保留人物身份、地点和事件类型提示；中文注释只在讲稿中显示。'
assert new.count(old)==1
new=new.replace(old,newlabel,1)
assert [t for t in read_const(new,'LISTENING_TRACKS')[0] if not t.get('historyOverview')]==[t for t in tracks if not t.get('historyOverview')]
for name in ['COURSE','KNOWLEDGE','LESSON_AUDIO']:assert read_const(new,name)[0]==read_const(html,name)[0]
for k in ['woxing_learning_v1','woxing_courses_v2','lazycow_handbook_beta_v1','woxing_english_voice_v1']:assert new.count(k)==html.count(k)
import tempfile
for s in re.findall(r'<script\b[^>]*>(.*?)</script>',new,re.S|re.I):
    if s.strip():
        with tempfile.NamedTemporaryFile(suffix='.js',mode='w',encoding='utf-8') as f:
            f.write(s);f.flush();subprocess.run(['node','--check',f.name],check=True)
htmlpath.write_text(new,encoding='utf-8')
print(f'PASS full history: {fmt(seconds)}; {spoken_segments} spoken segments; {requests_used} requests; 217 annotations; edge silence removed {removed:.2f}s',flush=True)
