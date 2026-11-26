from pathlib import Path
import json,os,shutil,subprocess,tempfile
ROOT=Path.cwd();WORK=ROOT/'work/studio-zh-supervision';SOURCE=ROOT/'codex-robotics-skills/skills/mujoco-studio-web/scripts';results=[]
with tempfile.TemporaryDirectory(prefix='switch-check-',dir=WORK) as temp:
 base=Path(temp).resolve();assert base.is_relative_to(WORK.resolve());fixture=base/'入口 空格';fixture.mkdir()
 for name in ['start-studiod.ps1','开启汉化.cmd','关闭汉化.cmd']:shutil.copy2(SOURCE/name,fixture/name)
 (fixture/'studiod.py').write_text('import os,sys,json,pathlib\npathlib.Path(os.environ["SRTP_CHILD_RESULT"]).write_text(json.dumps({"zh":os.environ.get("MUJOCO_STUDIO_ZH"),"argv":sys.argv[1:]},ensure_ascii=False),encoding="utf-8")\nsys.exit(int(os.environ.get("SRTP_TEST_EXIT","0")))\n',encoding='utf-8')
 harness=base/'harness.ps1';harness.write_text('''$ErrorActionPreference = 'Stop'
if ($env:SRTP_KIND -eq 'ps') {
  & $env:SRTP_ENTRY -Localization $env:SRTP_MODE -WorkspaceDir $env:SRTP_WORKSPACE -NoBrowser -Port 18123
} elseif ($env:SRTP_NOARGS -eq '1') {
  & $env:SRTP_ENTRY
} else {
  & $env:SRTP_ENTRY -WorkspaceDir $env:SRTP_WORKSPACE -NoBrowser -Port 18123
}
$code = $LASTEXITCODE
@{exists=(Test-Path Env:MUJOCO_STUDIO_ZH);after=[Environment]::GetEnvironmentVariable('MUJOCO_STUDIO_ZH','Process'); code=$code} | ConvertTo-Json | Set-Content -LiteralPath $env:SRTP_PARENT_RESULT -Encoding utf8
''',encoding='utf-8')
 cases=[('ps-on','ps','On',None,'1',0,False),('ps-off','ps','Off','1','0',0,False),('ps-default-unset','ps','Default',None,None,0,False),('ps-default-inherited','ps','Default','0','0',0,False),('ps-error-restore','ps','On','0','1',7,False),('cmd-on-arguments','cmd','On','0','1',0,False),('cmd-off-default-space-profile','cmd','Off','1','0',0,True),('cmd-error-code','cmd','On','0','1',7,False)]
 for name,kind,mode,before,expected,exitcode,noargs in cases:
  env=dict(os.environ);env['PYTHONIOENCODING']='utf-8';env.pop('MUJOCO_STUDIO_ZH',None)
  if before is not None:env['MUJOCO_STUDIO_ZH']=before
  child=base/(name+'-child.json');parent=base/(name+'-parent.json');workspace=base/'工作区 空格';entry=fixture/('start-studiod.ps1' if kind=='ps' else ('开启汉化.cmd' if mode=='On' else '关闭汉化.cmd'))
  env.update(SRTP_KIND=kind,SRTP_MODE=mode,SRTP_ENTRY=str(entry),SRTP_WORKSPACE=str(workspace),SRTP_CHILD_RESULT=str(child),SRTP_PARENT_RESULT=str(parent),SRTP_TEST_EXIT=str(exitcode),SRTP_NOARGS='1' if noargs else '0')
  if noargs:env['USERPROFILE']=str(base/'用户目录 空格')
  proc=subprocess.run(['pwsh','-NoProfile','-File',str(harness)],env=env,input='\n',capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=25)
  c=json.loads(child.read_text(encoding='utf-8-sig')) if child.exists() else {};p=json.loads(parent.read_text(encoding='utf-8-sig')) if parent.exists() else {};expected_workspace=str(Path(env['USERPROFILE'])/'mujoco_studio_default') if noargs else str(workspace)
  ok=bool(c and p and c.get('zh')==expected and p.get('exists')==(before is not None) and (before is None or p.get('after')==before) and p.get('code')==exitcode and ('--workspace_dir='+expected_workspace) in c.get('argv',[]))
  if not noargs:ok=ok and '--open_browser' not in c.get('argv',[]) and '--http_port=18123' in c.get('argv',[])
  results.append({'name':name,'passed':ok,'child':c,'parent':p,'host_exit':proc.returncode,'stderr':proc.stderr[-700:],'stdout_tail':proc.stdout[-900:] if not ok else ''})
report={'all_passed':all(r['passed'] for r in results),'cases':results,'note':'Real PowerShell/CMD launchers executed with a recording Python child; no GUI/browser/dependency install started.'};(ROOT/'evidence/studio-zh-community-20261118/one-click-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print('\n'.join(f"{r['name']}: {r['passed']}" for r in results));raise SystemExit(0 if report['all_passed'] else 1)
