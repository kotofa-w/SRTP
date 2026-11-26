from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools import subset
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.merge import Merger
import ast,json,hashlib,shutil
r=Path.cwd();w=r/'work/studio-zh-supervision/open-font';a=r/'codex-robotics-skills/skills/mujoco-studio-web/scripts/studiod/assets';original=Path('C:/Python313/Lib/site-packages/mujoco/studio/assets/AtkinsonHyperlegibleNext[wght].ttf')
# Preserve the original Latin font's complete repertoire, adding just the UI's CJK glyphs.
base=TTFont(original);baseline=set(base.getBestCmap());text='中文字体验证文件仿真视图帮助语言切换中文选项面板性能分析器保存重置配置退出'
for path in [a.parent/'studio_zh.py',a.parent/'i18n.py',a.parent/'templates/viewer_plugin.py']:
 for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
  if isinstance(node,ast.Constant) and isinstance(node.value,str):text+=node.value
chinese={ord(c) for c in text if '\u3400'<=c<='\u9fff'}
noto=TTFont(w/'NotoSansSC-VF.ttf');available=set(noto.getBestCmap());assert chinese<=available, 'Translation glyph absent from Noto'
opt=subset.Options();opt.layout_features=[];s=subset.Subsetter(options=opt);s.populate(unicodes=chinese);s.subset(noto)
if 'fvar' in noto:noto=instantiateVariableFont(noto,{'wght':400},inplace=True)
if 'fvar' in base:base=instantiateVariableFont(base,{'wght':400},inplace=True)
for font in [base,noto]:
 for table in ['BASE','DSIG','STAT','vhea','vmtx']:
  if table in font:del font[table]
base.save(w/'latin-static.ttf');noto.save(w/'chinese-static.ttf')
merged=Merger().merge([str(w/'latin-static.ttf'),str(w/'chinese-static.ttf')])
for name_id,name in [(1,'SRTP Studio Sans SC'),(4,'SRTP Studio Sans SC Regular'),(6,'SRTPStudioSansSC-Regular'),(16,'SRTP Studio Sans SC'),(17,'Regular')]:
 merged['name'].setName(name,name_id,3,1,0x409)
target=a/'AtkinsonHyperlegibleNext[wght].ttf';merged.save(target)
actual=set(TTFont(target).getBestCmap());assert baseline<=actual;assert chinese<=actual
shutil.copy2(w/'LICENSE.txt',a/'NotoSansSC-OFL.txt')
third=Path('C:/Python313/Lib/site-packages/mujoco-4.0.1.dist-info/licenses');shutil.copy2(third/'LICENSE',a/'MUJOCO-LICENSE.txt');shutil.copy2(third/'LICENSES_THIRD_PARTY.md',a/'MUJOCO-THIRD-PARTY-NOTICES.md')
license_text='\n\n'.join(str(rec.toUnicode()) for rec in base['name'].names if rec.nameID in [0,13,14]);(a/'ATKINSON-FONT-LICENSE.txt').write_text(license_text,encoding='utf-8')
source=json.loads((w/'source.json').read_text());report={'date':'2026-11-19','font':'SRTP Studio Sans SC Regular','source':source,'baseline_codepoints':len(baseline),'added_chinese_codepoints':len(chinese),'output_codepoints':len(actual),'missing_baseline':sorted(baseline-actual),'missing_translations':sorted(chinese-actual),'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'bytes':target.stat().st_size,'system_font_in_delivery':False};(r/'evidence/studio-zh-community-20261118/open-font.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=True))
