"""Render one handbook-ordered history section using the approved Azure voices."""
import hashlib,json,os,pathlib,re,subprocess,tempfile,time,urllib.request,urllib.error
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
ROOT=pathlib.Path('.')
ZH='zh-CN-XiaoxiaoMultilingualNeural'
EN='en-GB-SoniaNeural'
PARTS=json.loads(r'''[{"zh":"石器时代、青铜时代与铁器时代","en":"Stone, Bronze and Iron Ages","text":"我们先从英国历史最早的时期讲起。那时候，还没有今天所说的英格兰、苏格兰或者联合王国。最早生活在不列颠岛上的人靠打猎和采集食物为生，也就是 |hunter-gatherers|。这段时期叫石器时代，|Stone Age|。石器时代的大部分时间，不列颠和欧洲大陆之间有陆地相连。人们追随鹿群和马群来来往往。大约一万年前，英吉利海峡，也就是 |the English Channel|，将不列颠与欧洲大陆彻底分开。\n大约六千年前，第一批农民来到不列颠。他们的祖先很可能来自欧洲东南部，|south-east Europe|。随着农业的发展，人们建起了房屋、墓葬和纪念性建筑。今天在英格兰威尔特郡，|Wiltshire|，还能看到其中一处著名遗迹：巨石阵，|Stonehenge|。它很可能是举行季节性仪式的聚会场所。苏格兰北部海岸外的奥克尼群岛，|Orkney|，还有一座叫 |Skara Brae| 的史前村落。这是北欧保存最完好的史前村落，让考古学家了解石器时代末期人们的生活。\n大约四千年前，人们学会了制作青铜，进入青铜时代，|Bronze Age|。他们住在圆形房屋里，去世后被安葬在圆形土冢中，英文叫 |round barrows|。当时人们的金属加工技术相当高超，能制作青铜和黄金制成的工具、饰品及武器。接下来是铁器时代，|Iron Age|。人们开始用铁来制作工具和武器，仍住在圆形房屋里，但逐渐形成更大的聚居地，有些建成设防的山丘堡垒，|hill forts|。今天在英格兰多塞特郡，|Dorset|，还能看到一座规模宏大的山丘堡垒，|Maiden Castle|。当时多数居民是农民、手工艺人或者战士。他们说的语言属于凯尔特语族，|Celtic|。类似的语言当时在欧洲广泛使用，如今在威尔士、苏格兰和爱尔兰的部分地区仍有相关语言流传。铁器时代的文化和经济也相当发达。不列颠最早铸造的硬币就出现在这个时期，有些硬币上刻着国王的名字。教材把这看作英国有文字记录历史的开端。"},{"zh":"罗马人","en":"The Romans","text":"接下来，不列颠开始与罗马帝国产生密切联系。公元前五十五年，尤利乌斯·凯撒，|Julius Caesar|，率领罗马人入侵不列颠，但没有成功。此后近一百年，不列颠仍然独立于罗马帝国之外。公元四十三年，罗马皇帝克劳狄乌斯，|Emperor Claudius|，再次发起征服。虽然当地一些部落进行了抵抗，罗马还是占领了不列颠的大部分地区。抵抗者中有一位著名女性，布狄卡，|Boudicca|。她是生活在今天英格兰东部的艾西尼人，|Iceni|，的女王。今天伦敦威斯敏斯特桥附近、议会大厦旁还能看到她的雕像。\n不过，在今天苏格兰的一些地区，罗马始终没有取得统治权。为了阻挡皮克特人，|Picts|，也就是苏格兰人的祖先之一，哈德良皇帝在英格兰北部修建了哈德良长城，|Hadrian's Wall|，沿线还有不少堡垒。今天仍可看到部分遗迹，包括 |Housesteads| 和 |Vindolanda|。这里是徒步旅行的热门地点，也是联合国教科文组织认定的世界遗产，|UNESCO World Heritage Site|。\n罗马人在不列颠停留了大约四百年。他们修建道路和公共建筑，建立法律制度，并引进新的植物和动物。公元三世纪和四世纪，不列颠开始出现最早的基督徒群体。罗马统治结束以后，这片土地又迎来了新的移民和统治者。"},{"zh":"盎格鲁-撒克逊人","en":"The Anglo-Saxons","text":"公元四百一十年，罗马军队为了保卫帝国的其他地区而离开不列颠，此后再也没有回来。随后，来自欧洲北部的三个族群进入不列颠：朱特人，|Jutes|；盎格鲁人，|Angles|；以及撒克逊人，|Saxons|。他们的语言构成了现代英语的基础。当地人与这些新来者发生了战争。到公元六百年前后，盎格鲁-撒克逊王国已经建立起来，主要分布在今天的英格兰。其中一位国王的墓葬位于今天萨福克郡，|Suffolk|，的萨顿胡，|Sutton Hoo|。他与珍宝和盔甲一起被安葬在船中，船再由土丘覆盖。与此同时，不列颠西部的部分地区，包括今天威尔士的大部分地区，以及苏格兰，并没有受到盎格鲁-撒克逊人的统治。\n这些族群刚来到不列颠时并不信仰基督教。此后，传教士从不同方向来到这里。来自爱尔兰的传教士在北部传播基督教，其中最著名的是后来成为爱尔兰守护圣人的圣帕特里克，|St Patrick|，以及圣科伦巴，|St Columba|。圣科伦巴在苏格兰近海的爱奥那岛，|Iona|，建立了一座修道院。南部则由圣奥古斯丁，|St Augustine|，率领来自罗马的传教士传播基督教。他后来成为第一任坎特伯雷大主教，|Archbishop of Canterbury|。"},{"zh":"维京人","en":"The Vikings","text":"到公元七百八十九年，来自丹麦和挪威的维京人，|Vikings|，开始到不列颠沿海城镇劫掠，掠走财物和奴隶。后来，一些维京人留了下来，在英格兰东部和苏格兰建立自己的社区。为了抵抗维京人，英格兰的盎格鲁-撒克逊王国在阿尔弗雷德大帝，|Alfred the Great|，的领导下联合起来，并击败了维京人。不过，许多维京人仍然定居在英格兰的东部和北部，这片地区被称为丹麦法区，|Danelaw|。今天的格里姆斯比，|Grimsby|，和斯肯索普，|Scunthorpe|，等地名就来自维京人的语言。这些定居者逐渐融入当地社会，有些人也改信了基督教。\n此后，盎格鲁-撒克逊国王继续统治今天的英格兰，中间有一段较短的时期由丹麦国王统治，第一位就是克努特，|Cnut|，又名 |Canute|。与此同时，在北方，维京人的威胁促使当地人民联合，在肯尼思·麦克阿尔平，|Kenneth MacAlpin|，的统治下形成一个王国。从这个时期开始，人们逐渐用苏格兰，|Scotland|，这个名称来称呼那个国家。"},{"zh":"诺曼征服","en":"The Norman Conquest","text":"公元一千零六十六年，是英格兰历史上非常重要的一年。来自今天法国北部的诺曼底公爵威廉，|William, Duke of Normandy|，率军来到英格兰，在黑斯廷斯战役，|Battle of Hastings|，中击败了撒克逊国王哈罗德，|Harold|。哈罗德在战役中阵亡，威廉成为英格兰国王，后来被称为征服者威廉，|William the Conqueror|。这场战役被记录在一件著名的刺绣作品中，叫作贝叶挂毯，|Bayeux Tapestry|，今天仍可以在法国看到。\n诺曼征服，|Norman Conquest|，是教材所说的最后一次成功征服英格兰的外国入侵。它给英格兰的政府制度和社会结构带来了很大的变化。新的统治阶层使用诺曼法语，这也影响了现代英语的发展。诺曼人起初还征服了威尔士，但威尔士人后来逐渐夺回部分领土。在英格兰与苏格兰的边境，苏格兰人与诺曼人发生冲突；诺曼人占领了一些边境地区，但没有征服苏格兰。\n威廉成为国王后，派人到英格兰各地调查城镇和村庄，记录当地居民、土地所有者以及他们拥有的牲畜。这些资料编成了末日审判书，|Domesday Book|。这本书一直保存到今天，让我们能够了解诺曼征服后英格兰社会的情况。\n到这里，早期英国这一节就结束了。接下来的中世纪，将进一步讲述各地王国的发展以及君主权力如何受到限制。"}]''')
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
assert len(PARTS)==5
for p in PARTS:ssml(p['text'])
out=ROOT/'audio/azure-story-v1';out.mkdir(parents=True,exist_ok=True)
target=out/'early-britain.mp3'
with tempfile.TemporaryDirectory() as tmp:
    tmp=pathlib.Path(tmp);durations=[]
    for i,p in enumerate(PARTS):
        path=tmp/f'part-{i}.mp3'
        d=render(p,path);durations.append(d)
        print(f'PASS {p["en"]}: {d:.1f}s',flush=True)
    listing=tmp/'concat.txt'
    listing.write_text(''.join(f"file 'part-{i}.mp3'\n" for i in range(len(PARTS))))
    subprocess.run(['ffmpeg','-v','error','-xerror','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy',str(target)],check=True)
seconds=probe(target)
assert abs(seconds-sum(durations))<3
assert target.stat().st_size<15_000_000
fmt=lambda s:f'{round(s)//60}:{round(s)%60:02d}'
track={'id':'story-3.7','zh':'早期英国 · 教材连贯讲解','en':'Early Britain · handbook narration','section':'History','handbookTopics':['3.7'],'file':target.name,'src':'./audio/azure-story-v1/'+target.name,'duration':fmt(seconds),'seconds':round(seconds,3),'handbookNarration':True,'sourcePages':[39,40,41,42],'voice':'Azure Xiaoxiao Multilingual + Sonia (UK)','transcript':[line for p in PARTS for line in [p['zh']+' · '+p['en'],*p['text'].replace('|','').splitlines()]]}
report={'track':track,'source':'User-provided life the uk course.pdf, section 3.7, PDF pages 39–42','parts':[{'title':p['en'],'startSeconds':round(sum(durations[:i]),2),'durationSeconds':round(durations[i],2)} for i,p in enumerate(PARTS)],'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'speechReview':'Voice approved; new narration awaits native listener review'}
(out/'early-britain.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
htmlpath=ROOT/'index.html';html=htmlpath.read_text(encoding='utf-8')
tracks,start,end=const(html,'LISTENING_TRACKS')
assert any(t['id']=='topic-3.7' for t in tracks)
# Only Early Britain gets a different main track. Preserve old files and all individual revision lessons.
old=[t for t in tracks if t.get('handbookTopics')==['3.7']]
assert len(old)==3
tracks=[t for t in tracks if t not in old]
tracks.insert(0,track)
new=html[:start]+json.dumps(tracks,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')+html[end:]
anchor="if(track.continuous)card.append"
assert new.count(anchor)==1
new=new.replace(anchor,"if(track.handbookNarration)card.append(nodes('p','small muted','按教材顺序完整讲解 · Handbook section in order'));\n  "+anchor,1)
for name in ['COURSE','KNOWLEDGE','LESSON_AUDIO']:
    assert const(new,name)[0]==const(html,name)[0]
for k in ['woxing_learning_v1','woxing_courses_v2','lazycow_handbook_beta_v1','woxing_english_voice_v1']:assert new.count(k)==html.count(k)
for n,s in enumerate(re.findall(r'<script\\b[^>]*>(.*?)</script>',new,re.S|re.I)):
    if s.strip():
        with tempfile.NamedTemporaryFile(suffix='.js',mode='w',encoding='utf-8') as f:
            f.write(s);f.flush();subprocess.run(['node','--check',f.name],check=True)
htmlpath.write_text(new,encoding='utf-8')
print('PASS verified chronological main narration, '+fmt(seconds)+'; revision and progress preserved',flush=True)
