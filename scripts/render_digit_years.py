"""Apply digit-by-digit Mandarin calendar-year speech to active recordings only.
Keep source/display text, lesson IDs, quiz data, and approved V5 intro unchanged.
Run --preflight without Azure or audio assets to audit every active script.
"""
import argparse, hashlib, json, pathlib, re, subprocess, tempfile, time, os, urllib.request, urllib.error
from xml.sax.saxutils import escape
import xml.etree.ElementTree as ET

ROOT=pathlib.Path('.')
ZH='zh-CN-XiaoxiaoMultilingualNeural'
EN='en-GB-SoniaNeural'
DIGITS='零一二三四五六七八九'
# Four-digit calendar years plus explicit three-digit dates in the supplied corpus.
NUM=r'[0-9零〇一二三四五六七八九十百千]+'
YEAR=re.compile(r'(?<![0-9零〇一二三四五六七八九十百千])('+NUM+r')(?=\s*(?:年|[至到–—-]\s*'+NUM+r'\s*年))')
def value(raw):
    if raw.isascii() and raw.isdigit(): return int(raw)
    raw=raw.replace('〇','零')
    if all(c in DIGITS for c in raw): return int(''.join(str(DIGITS.index(c)) for c in raw))
    if not all(c in DIGITS+'十百千' for c in raw): return None
    total=0; current=0
    for c in raw:
        if c in DIGITS: current=DIGITS.index(c)
        else: total+=(current or 1)*{'十':10,'百':100,'千':1000}[c]; current=0
    return total+current
def normalize(text):
    def one(m):
        raw=m[1]; n=value(raw)
        if n is None or not(1000<=n<=2100 or n in (410,789)): return raw
        # True elapsed durations, unlike calendar intervals, are not years.
        if re.match(r'年前',text[m.end():]) and not re.match(r'年前后',text[m.end():]): return raw
        return ''.join(DIGITS[int(d)] for d in str(n))
    return YEAR.sub(one,text)

def marked(text):
    chunks=text.split('|'); assert len(chunks)%2==1
    return '|'.join(normalize(s) if i%2==0 else s for i,s in enumerate(chunks))
assert marked('1066年，一千六百八十九年，1680至1720年间，公元410年，六千年前，四百年，|London 2012 medal table|')=='一零六六年，一六八九年，一六八零至一七二零年间，公元四一零年，六千年前，四百年，|London 2012 medal table|'
assert marked('一九四五年，2012年，24题45分钟，5000米，五十五年，四十三年')=='一九四五年，二零一二年，24题45分钟，5000米，五十五年，四十三年'

def read_json(path): return json.loads(path.read_text(encoding='utf-8'))
def write_json(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def const(html,name):
    at=html.index('const '+name+'=')+len('const '+name+'=')
    obj,n=json.JSONDecoder().raw_decode(html[at:])
    return obj,at,at+n
def fmt(s): return f'{round(s)//60}:{round(s)%60:02d}'
def src(t): return ROOT/t['src'].removeprefix('./')
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def probe(path):
    inf=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    assert len(inf['streams'])==1 and inf['streams'][0]['codec_name']=='mp3'
    d=float(inf['format']['duration']);assert d>2 and path.stat().st_size<99_000_000
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(path),'-f','null','-'],check=True)
    return round(d,3)
# Reuse the validated course segmentation source verbatim (without running its legacy UI migration).
course_renderer=(ROOT/'scripts/render_azure_audio.py').read_text(encoding='utf-8')
zh,en=ZH,EN
exec(course_renderer[course_renderer.index('latin=re.compile'):course_renderer.index('batches={')])
def story_ssml(text):
    chunks=text.split('|');assert len(chunks)%2==1 and len(chunks)<=50
    body=''.join(f'<voice name="{EN if i%2 else ZH}"><prosody rate="-8%">{escape(s.strip())}</prosody></voice>' for i,s in enumerate(chunks) if s.strip())
    doc='<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-CN">'+body+'</speak>'
    ET.fromstring(doc);assert len(doc.encode())<64000
    return doc.encode()
last=0
def render(payload,path):
    global last
    region=os.environ['SPEECH_REGION'].strip().lower();key=os.environ['SPEECH_KEY'];assert key and re.fullmatch('[a-z0-9]+',region)
    for attempt in range(4):
        time.sleep(max(0,3.5-(time.monotonic()-last)));last=time.monotonic()
        req=urllib.request.Request(f'https://{region}.tts.speech.microsoft.com/cognitiveservices/v1',data=payload,headers={'Ocp-Apim-Subscription-Key':key,'Content-Type':'application/ssml+xml','X-Microsoft-OutputFormat':'audio-24khz-96kbitrate-mono-mp3','User-Agent':'I-Can-Digit-Years'},method='POST')
        try:
            with urllib.request.urlopen(req,timeout=120) as r: data=r.read()
            assert len(data)>1000 and (data.startswith(b'ID3') or (data[0]==255 and data[1]&224==224))
            path.write_bytes(data);return probe(path)
        except urllib.error.HTTPError as e:
            if e.code not in (429,500,502,503,504) or attempt==3: raise RuntimeError(f'Azure HTTP {e.code}') from None
            time.sleep(15*(attempt+1))
        except (TimeoutError,urllib.error.URLError):
            if attempt==3:raise RuntimeError('Azure connection failed') from None
            time.sleep(10*(attempt+1))
def concat(files,target):
    with tempfile.TemporaryDirectory() as work:
        p=pathlib.Path(work)
        for i,f in enumerate(files): (p/f'{i}.mp3').symlink_to(f.resolve())
        listing=p/'concat.txt';listing.write_text(''.join(f"file '{i}.mp3'\n" for i in range(len(files))))
        subprocess.run(['ffmpeg','-v','error','-xerror','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy',str(target)],check=True)
    return probe(target)
def changed(t,p,d):
    return {**t,'src':'./'+p.as_posix(),'seconds':d,'duration':fmt(d),'speechReview':'Digit-year script and MP3 technically verified; individual listening review pending'}
def summary(t,p):
    return {'id':t['id'],'src':t['src'],'seconds':t['seconds'],'bytes':p.stat().st_size,'sha256':digest(p)}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--preflight',action='store_true');args=parser.parse_args()
    htmlpath=ROOT/'index.html';html=htmlpath.read_text(encoding='utf-8')
    original,_,_=const(html,'LISTENING_TRACKS');lessons,_,_=const(html,'LESSON_AUDIO')
    tracks={t['id']:t for t in original};intro=tracks['story-history-overview'];assert intro['file']=='history-overview-v5.mp3'
    plan=read_json(ROOT/'scripts/azure-audio-plan-v1.json'); allplan={t['id']:t for t in plan['lessons']+plan['overview']}
    storyplan=read_json(ROOT/'scripts/history-handbook-narrations-v1.json')['chapters']
    earlysource=(ROOT/'scripts/render_early_britain_story.py').read_text(encoding='utf-8')
    early=json.loads(re.search(r"PARTS=json.loads\(r'''([\s\S]*?)'''\)",earlysource)[1])
    stories={'story-3.7':early,**{'story-'+c['id']:c['parts'] for c in storyplan}}
    assert len(lessons)==95 and len(original)==42 and len(stories)==6
    allactive={**lessons,**tracks}
    direct={i:t for i,t in allactive.items() if i in allplan}
    topics={i:t for i,t in tracks.items() if t.get('continuous')}
    assert set(allactive)==set(direct)|set(topics)|set(stories)|{'story-history-overview','story-complete-history'}
    # Apply to spoken Mandarin only. Preserve unmodified text in the app.
    updates={i:marked(allplan[i]['script']) for i in direct}
    affected={i for i,v in updates.items() if v!=allplan[i]['script']}
    for i,v in updates.items(): ssml_for(segments(v))
    story_updates={i:[marked(p['text']) for p in ps] for i,ps in stories.items()}
    affected_story={i for i,ps in stories.items() if any(p['text']!=s for p,s in zip(ps,story_updates[i]))}
    for ps in story_updates.values():
        for s in ps: story_ssml(s)
    dependent={i for i,t in topics.items() if set(t['lessonIds'])&affected}
    print(json.dumps({'active':len(allactive),'intro_unchanged':intro['id'],'direct_changed':sorted(affected),'stories_changed':sorted(affected_story),'continuous_changed':sorted(dependent),'complete_rebuild':bool(affected_story)},ensure_ascii=False,indent=2),flush=True)
    if args.preflight:return
    out=ROOT/'audio/digit-years-v1';out.mkdir(parents=True,exist_ok=True)
    before_hash=digest(src(intro));results=[]
    for i in sorted(affected):
        t=allactive[i];target=out/t['file'];d=render(ssml_for(segments(updates[i])),target)
        assert .65*t['seconds']<d<1.5*t['seconds'],(i,d)
        allactive[i]=changed(t,target,d);results.append(summary(allactive[i],target));print('PASS',i,d,flush=True)
    for i in sorted(dependent):
        t=topics[i];target=out/t['file'];items=[allactive[j] for j in t['lessonIds']]
        d=concat([src(j) for j in items],target);assert abs(d-sum(j['seconds'] for j in items))<max(3,.25*len(items))
        allactive[i]=changed(t,target,d);results.append(summary(allactive[i],target));print('PASS',i,d,flush=True)
    for i in sorted(affected_story):
        t=tracks[i];target=out/t['file']
        with tempfile.TemporaryDirectory() as tmp:
            files=[];durations=[]
            for n,s in enumerate(story_updates[i]):
                part=pathlib.Path(tmp)/f'{n}.mp3';durations.append(render(story_ssml(s),part));files.append(part)
            d=concat(files,target)
        assert abs(d-sum(durations))<max(3,.25*len(durations)) and .65*t['seconds']<d<1.5*t['seconds']
        allactive[i]=changed(t,target,d);results.append(summary(allactive[i],target))
        write_json(out/(target.stem+'.json'),{'track':allactive[i],'parts':[{'title':p['en'],'startSeconds':round(sum(durations[:n]),3),'durationSeconds':durations[n]} for n,p in enumerate(stories[i])],**summary(allactive[i],target)})
        print('PASS',i,d,flush=True)
    if affected_story:
        t=tracks['story-complete-history']; target=out/t['file']
        headings=['第一部分，早期英国。','第二部分，中世纪。','第三部分，都铎与斯图亚特王朝。','第四部分，全球强国。','第五部分，二十世纪。','第六部分，一九四五年以来的英国。']
        chapters=[];durations=[]
        with tempfile.TemporaryDirectory() as tmp:
            files=[]
            for n,(chapter,heading) in enumerate(zip(t['chapters'],headings)):
                item=allactive['story-'+chapter['id']]
                f=pathlib.Path(tmp)/f'heading-{n}.mp3';hd=render(story_ssml(heading+' |'+chapter['en']+'|。'),f)
                start=sum(durations);chapters.append({**chapter,'startSeconds':round(start,3),'timestamp':fmt(start),'headingSeconds':hd,'narrationSeconds':item['seconds']})
                files.extend([f,src(item)]);durations.extend([hd,item['seconds']])
            d=concat(files,target)
        assert abs(d-sum(durations))<5 and .65*t['seconds']<d<1.5*t['seconds']
        allactive[t['id']]={**changed(t,target,d),'chapters':chapters};results.append(summary(allactive[t['id']],target))
        write_json(out/(target.stem+'.json'),{'track':allactive[t['id']],**summary(allactive[t['id']],target)})
    assert allactive[intro['id']]==intro and digest(src(intro))==before_hash
    finaltracks=[allactive[t['id']] for t in original];finallessons={i:allactive[i] for i in lessons}
    new=html
    for name,obj in [('LISTENING_TRACKS',finaltracks),('LESSON_AUDIO',finallessons)]:
        _,a,b=const(new,name);new=new[:a]+json.dumps(obj,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')+new[b:]
    for name in ('COURSE','KNOWLEDGE','TIMELINE','ENGLISH_RECORDINGS'):assert const(new,name)[0]==const(html,name)[0]
    for k in ('woxing_learning_v1','woxing_courses_v2','lazycow_handbook_beta_v1','woxing_english_voice_v1'):assert new.count(k)==html.count(k)
    assert [t['id'] for t in finaltracks]==[t['id'] for t in original]
    for i,t in allactive.items():
        assert src(t).exists()
        assert t.get('transcript')==({**lessons,**tracks}[i]).get('transcript')
    for s in re.findall(r'<script\b[^>]*>(.*?)</script>',new,re.S|re.I):
        if s.strip():
            with tempfile.NamedTemporaryFile(suffix='.js',mode='w',encoding='utf-8') as f:
                f.write(s);f.flush();subprocess.run(['node','--check',f.name],check=True)
    write_json(out/'validation.json',{'active':len(allactive),'intro_sha256':before_hash,'updated':results,'unchanged':[i for i in allactive if i not in {r['id'] for r in results}],'speech':'Mandarin calendar years expressed as digit characters; original English spans and visible transcripts retained. Native listening review pending.'})
    htmlpath.write_text(new,encoding='utf-8')
    print('PASS',len(results),'updated files; intro, written curriculum, audio order, IDs and progress keys preserved',flush=True)
if __name__=='__main__':main()
