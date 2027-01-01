import os, re, time, urllib.request, urllib.error, wave, array, io, pathlib, subprocess, json, hashlib, math, sys
from xml.sax.saxutils import escape

from collections import Counter
ZH='zh-CN-XiaoxiaoMultilingualNeural'
EN='en-GB-SoniaNeural'
rate=24000
key=os.environ.get('SPEECH_KEY','preflight' if '--preflight' in sys.argv else ''); region=os.environ.get('SPEECH_REGION','uksouth' if '--preflight' in sys.argv else '').strip().lower()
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
            with urllib.request.urlopen(request,timeout=90) as response:
                data=response.read()
                status=response.status
                mime=response.headers.get('Content-Type','')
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
            print(f'Invalid {fmt} payload for {voice}, {len(data)} bytes HTTP {status} {mime}: {type(e).__name__}',flush=True)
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
GEOGRAPHY=set(["Britain","France","England","Scotland","United Kingdom","south-east Europe","Orkney","Wales","Denmark","Norway","Normandy","Ireland","Dublin","England and France","Kingdom of Great Britain","Scotland and Ireland","England and Scotland","Great Britain","America","Great Britain and Ireland","United Kingdom of Great Britain and Ireland","London","Irish Free State","Northern Ireland","Germany","Poland","Dunkirk","the Caribbean","South Asia","England, Scotland and Wales","Republic of Ireland"])
def parse_original(text):
    chunks=text.split('|')
    assert len(chunks)%2==1
    result=[]
    for i,chunk in enumerate(chunks):
        if not chunk.strip():continue
        if i%2:
            fields=chunk.split('~')
            assert len(fields) in (2,3) and all(fields),fields
            # Display English and Chinese annotation are separate from spoken English.
            # The optional third field gives an explicit English reading of regnal numbers.
            spoken=fields[2] if len(fields)==3 else fields[0]
            assert re.search(r'[A-Za-z]',spoken) and not re.search(r'[\u3400-\u9fff]',spoken),fields
            result.append((EN,spoken,fields[0],fields[1]))
        else:
            result.append((ZH,chunk,None,None))
    return result
def parse(text):
    # Geography is spoken in Mandarin; keep exactly the original English notes for memorisation.
    return [(ZH,zh,en,zh) if en in GEOGRAPHY else (v,words,en,zh)
            for v,words,en,zh in parse_original(text)]
def spoken_parse(text):
    # Coalesce neighboring Mandarin phrases to pronounce names in context instead
    # of switching voices or adding artificial silence at ordinary place names.
    result=[]
    for v,words,en,zh in parse(text):
        if v==ZH and result and result[-1][0]==ZH:
            result[-1]=(ZH,result[-1][1]+words,None,None)
        else:
            result.append((v,words,None,None))
    return result
def annotations(text):
    return [{'en':en,'zh':zh,'geo':True} if en in GEOGRAPHY
            else {'en':en,'zh':zh} if en is not None else {'text':words}
            for v,words,en,zh in parse(text)]
def display_text(row):
    return ''.join(item['zh'] if item.get('geo') else item.get('text',item.get('en','')) for item in row)
def digit_years(text):
    # All four-digit calendar years are read digit by digit, not as whole numbers.
    # Ancient two-digit years and elapsed durations keep their natural Mandarin readings.
    return text.replace('一千零六十六年','一零六六年')

htmlpath=ROOT/'index.html'
html=htmlpath.read_text(encoding='utf-8')
tracks,start,end=read_const(html,'LISTENING_TRACKS')
previous=[t for t in tracks if t.get('historyOverview')]
assert len(previous)==1 and previous[0]['file']=='history-overview-v4.mp3'
previous=previous[0]
source_parts=json.loads((ROOT/'scripts/history-overview-v3.json').read_text(encoding='utf-8'))['parts']
assert len(source_parts)==7
# Ensure the source matches the already approved v4 transcript, independently of v5 edits.
original_rows=[]
for part in source_parts:
    original_rows.append([{'text':part['zh']+' · '+part['en']}])
    for para in part['text'].split('\n'):
        original_rows.append([{'en':en,'zh':zh} if en is not None else {'text':s} for v,s,en,zh in parse_original(para)])
assert original_rows==previous['annotatedTranscript']
parts=[{**p,'text':digit_years(p['text'])} for p in source_parts]
parsed=[spoken_parse(p['text']) for p in parts]
assert sum(en is not None for p in parts for v,s,en,zh in parse(p['text']))==217
geo_count=sum(en in GEOGRAPHY for p in parts for v,s,en,zh in parse(p['text']))
assert geo_count>0
assert parse('中文|Britain~不列颠|中文')[1]==(ZH,'不列颠','Britain','不列颠')
assert parse('中文|Henry VIII~亨利八世~Henry the Eighth|中文')[1]==(EN,'Henry the Eighth','Henry VIII','亨利八世')
assert spoken_parse('到|France~法国|旅行')==[(ZH,'到法国旅行',None,None)]
assert all(re.search(r'[A-Za-z]',s) and not re.search(r'[\u3400-\u9fff]',s) for p in parsed for v,s,*_ in p if v==EN)
assert sum(v==EN for p in parsed for v,*_ in p)==217-geo_count
assert all('一千零六十六年' not in p['text'] for p in parts)
assert sum(p['text'].count('一零六六年') for p in parts)==2
preflight_rows=[]
preflight_text=[]
for part in parts:
    heading=part['zh']+' · '+part['en']
    preflight_rows.append([{'text':heading}])
    preflight_text.append(heading)
    for para in part['text'].split('\n'):
        row=annotations(para)
        preflight_rows.append(row)
        preflight_text.append(display_text(row))
assert [(seg['en'],seg['zh']) for row in preflight_rows for seg in row if 'en' in seg]==[(seg['en'],seg['zh']) for row in original_rows for seg in row if 'en' in seg]
print(f'PASS preflight: {geo_count} geographical occurrences spoken in Mandarin; {217-geo_count} English key terms; 217 bilingual annotations preserved',flush=True)
if '--preflight' in sys.argv:sys.exit(0)
key_counts=Counter((v,s.strip()) for part in parsed for v,s,*_ in part if any(c.isalnum() for c in s))
# Synthesize in small single-language batches, English first to isolate the
# previously failing voice. Keep the audition's exact SSML, pace and edge trim.
# Valid clips survive failed jobs via the workflow's private Actions cache.
cache_dir=ROOT/'.history-v5-validated-clips'
cache_dir.mkdir(exist_ok=True)
recipe='audition-v1-24k-mono-8pct-edge85-55ms'
def clip_file(voice,words):
    return cache_dir/(hashlib.sha256(json.dumps([recipe,voice,words],ensure_ascii=False).encode()).hexdigest()+'.json')
def get_cached(voice,words):
    import base64
    path=clip_file(voice,words)
    if not path.exists():return None
    try:
        d=json.loads(path.read_text())
        assert (d['recipe'],d['voice'],d['words'])==(recipe,voice,words)
        raw=base64.b64decode(d['pcm'],validate=True)
        assert hashlib.sha256(raw).hexdigest()==d['sha256']
        assert 2400<=len(raw)<=rate*2*120 and len(raw)%2==0
        clip=array.array('h',raw)
        if sys.byteorder!='little':clip.byteswap()
        assert max(map(abs,clip),default=0)>85
        assert 0<=d['cut']<=120
        return clip,d['cut']
    except (ValueError,KeyError,AssertionError,TypeError):
        path.unlink()
        return None
def save_cached(voice,words,clip,cut):
    import base64
    assert len(clip)>=1200 and max(map(abs,clip),default=0)>85
    raw=clip.tobytes() if sys.byteorder=='little' else array.array('h',clip).tobytes()
    assert sys.byteorder=='little','cache requires little-endian runner'
    path=clip_file(voice,words)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps({'recipe':recipe,'voice':voice,'words':words,
       'pcm':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest(),'cut':cut}))
    tmp.replace(path)

cache={}
fresh=0
reused=0
batch_size=8
batches_validated=0
for voice in (EN,ZH):
    unique=[k for k in key_counts if k[0]==voice]
    # Stop after any failing batch; never publish incomplete audio.
    for off in range(0,len(unique),batch_size):
        failures=[]
        batch=unique[off:off+batch_size]
        print(f'BATCH {voice} {off//batch_size+1}/{math.ceil(len(unique)/batch_size)} ({len(batch)} clips)',flush=True)
        for k in batch:
            try:
                result=get_cached(*k)
                if result is None:
                    result=trim_edges(render(*k))
                    save_cached(*k,*result)
                    fresh+=1
                else:reused+=1
                cache[k]=result
                print(f'VALID {voice} {k[1][:45]} {len(result[0])/rate:.2f}s',flush=True)
            except (RuntimeError,AssertionError,ValueError) as e:
                failures.append(k[1])
                print(f'FAILED {voice} {k[1][:45]}: {type(e).__name__}',flush=True)
                # Stop promptly on auth, quota or connection faults; do not
                # burn the entire batch on a known global service failure.
                if 'Azure HTTP' in str(e) or 'connection failed' in str(e):break
        if failures:
            raise RuntimeError(f'Stopped after isolated batch; {len(failures)} clips failed, {len(cache)} verified; no release')
        batches_validated+=1
        print(f'VALIDATED batch {batches_validated}; {len(cache)}/{len(key_counts)} unique clips',flush=True)
        if off+batch_size<len(unique):time.sleep(5)
    # Let the sentence/voice service settle before switching language.
    time.sleep(5)
assert set(cache)==set(key_counts)
output=array.array('h');removed=0;boundaries=[];chapters=[];transcript=[];annotated=[]
requests_used=fresh;spoken_segments=0;punct_only=0
prev=''
for chapter_idx,part in enumerate(parts):
    if chapter_idx:
        output.extend(array.array('h',[0])*round(rate*.35))
    beginning=len(output)/rate
    chapters.append({'id':str(chapter_idx+1),'zh':part['zh'],'en':part['en'],'startSeconds':round(beginning,3),'timestamp':fmt(beginning)})
    heading=part['zh']+' · '+part['en']
    transcript.append(heading);annotated.append([{'text':heading}])
    for para in part['text'].split('\n'):
        row=annotations(para)
        annotated.append(row);transcript.append(display_text(row))
    for i,(voice,words,en,zh) in enumerate(parsed[chapter_idx]):
        # Five punctuation-only tokens are pauses, not speech API calls.
        words=words.strip()
        if not any(c.isalnum() for c in words):
            punct_only+=1
            prev=words
            continue
        cache_key=(voice,words)
        clip,cut=cache[cache_key]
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
assert requests_used+reused==len(key_counts)
assert transcript==preflight_text and annotated==preflight_rows,'narrative differs from validated v5'
out=ROOT/'audio/azure-story-v1'
wav=pathlib.Path('/tmp/history-v5.wav')
with wave.open(str(wav),'wb') as w:
    w.setparams((1,2,rate,0,'NONE','not compressed'));w.writeframes(output.tobytes())
target=out/'history-overview-v5.mp3'
subprocess.run(['ffmpeg','-v','error','-xerror','-y','-i',str(wav),'-codec:a','libmp3lame','-b:a','96k',str(target)],check=True)
subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(target),'-f','null','-'],check=True)
seconds=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(target)]))
assert 600<seconds<2400 and abs(seconds-len(output)/rate)<1,seconds
track={**previous,'zh':'英国历史故事 · 中文地名与年份优化版','en':'The story of Britain · revised edition','file':target.name,'src':'./audio/azure-story-v1/'+target.name,'duration':fmt(seconds),'seconds':round(seconds,3),'chapters':chapters,'transcript':transcript,'annotatedTranscript':annotated,'historyOverviewRevision':5,'voice':'Azure Xiaoxiao Multilingual Mandarin + Sonia British English, edge-only silence trimming'}
report={'track':track,'voices':[ZH,EN],'approvedAudition':'history-dual-voice-audition.mp3','segments':spoken_segments,'synthesisRequests':requests_used,'validatedUniqueClips':len(key_counts),'reusedValidatedClips':reused,'validatedBatches':batches_validated,'punctuationOnlyPauses':punct_only,'edgeSilenceRemovedSeconds':round(removed,2),'boundaries':boundaries,'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'annotatedTermOccurrences':217,'geographyOccurrencesSpokenInMandarin':geo_count,'englishOccurrencesSpoken':217-geo_count,'geographyTerms':sorted(GEOGRAPHY),'validation':'Seven story chapters preserved; Mandarin geography and digit-by-digit four-digit years; 217 bilingual annotations; verified dual-voice audio.'}
(out/'history-overview-v5.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
newtracks=[track if t.get('historyOverview') else t for t in tracks]
new=html[:start]+json.dumps(newtracks,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')+html[end:]
old='双语优化正式版：普通话和英式英语分别朗读，保留人物身份、地点和事件类型提示；中文注释只在讲稿中显示。'
newlabel='中文地名与年份优化版：普通地名用中文连续讲解，关键人名、事件和考点用英式英语；四位年份逐位朗读。'
assert new.count(old)==1
new=new.replace(old,newlabel,1)
oldnote="英文为考试记忆词，括号内中文仅供阅读。"
newnote="重点考点用英文朗读，普通地名用中文朗读；括号内为对应译名。"
assert new.count(oldnote)==1
new=new.replace(oldnote,newnote,1)
oldseg="if(seg.en){p.append(nodes('strong','history-term-en',seg.en),nodes('span','history-term-note','（'+seg.zh+'）'))}"
newseg="if(seg.geo){p.append(document.createTextNode(seg.zh),nodes('span','history-term-note','（'+seg.en+'）'))}else "+oldseg
assert new.count(oldseg)==1
new=new.replace(oldseg,newseg,1)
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
