# Copyright 2026 DeepMind Technologies Limited
# Licensed under the Apache License, Version 2.0
"""Viewer-side Dear ImGui Studio plugin with Chinese Localization & Terminology preservation."""

import base64
import os
import pathlib
import zlib

import messages as user_messages
from mujoco.studio import messages
from mujoco.studio import plugin
from mujoco.studio.app import plugins as app_plugins

imgui = app_plugins.imgui

# 工作空间路径与热重载监听文件
WORKSPACE_DIR = pathlib.Path(os.path.abspath(__file__)).parent
EDITABLE_FILES = (
    'messages.py',
    'sim_plugin.py',
    'viewer_plugin.py',
)


def _short_path(path: pathlib.Path) -> str:
  home = pathlib.Path.home()
  return (
      '~/' + str(path.relative_to(home))
      if path.is_relative_to(home)
      else str(path)
  )


class ViewerPlugin(plugin.ViewerPlugin):
  """仿真试验控制台 (Simulation Playground): 动态调整场景参数并重新投放观察。"""

  seed: int = 0
  drop_height: float = 0.5
  toy_scale: float = 1.0
  telemetry: user_messages.DropTelemetry = user_messages.DropTelemetry()
  window_open: bool = True
  show_chinese: bool = True

  @messages.handler
  def on_telemetry(self, snapshot: user_messages.DropTelemetry) -> None:
    self.telemetry = snapshot

  def _send_config(self) -> None:
    self.viewer.send_to_sim(
        user_messages.SceneConfig(
            seed=self.seed,
            drop_height=self.drop_height,
            toy_scale=self.toy_scale,
        )
    )

  def _translation(self, text: str, *, inline: bool = False) -> None:
    if not self.show_chinese:
      return
    if inline:
      imgui.SameLine()
    _chinese(text)

  def _parameter_label(self, text: str) -> None:
    if self.show_chinese:
      _chinese(text, frame_aligned=True)
      imgui.SameLine()
    # Reserve space for the longest native label in either language mode.
    native_label_width = imgui.CalcTextSize('Drop Height (m)').x
    imgui.SetNextItemWidth(-(native_label_width + 10))

  @messages.handler
  def on_build_gui(self, event: messages.BuildGuiEvent) -> None:
    del event
    if not self.window_open:
      return
    viewport_width = imgui.GetIO().DisplaySize.x
    max_width = max(1.0, viewport_width - 24.0)
    imgui.SetNextWindowPos(imgui.Vec2(12, 40), imgui.Cond.FirstUseEver)
    imgui.SetNextWindowSize(
        imgui.Vec2(min(520, max_width), 0), imgui.Cond.FirstUseEver
    )
    imgui.SetNextWindowSizeConstraints(
        imgui.Vec2(min(280, max_width), 0), imgui.Vec2(max_width, 10000)
    )
    expanded, self.window_open = imgui.Begin(
        'Simulation Playground###SimulationPlaygroundWindow', self.window_open
    )
    try:
      if not expanded:
        return

      language_button = 'English only' if self.show_chinese else 'Show Chinese'
      if imgui.SmallButton(f'{language_button}###PanelLanguage'):
        self.show_chinese = not self.show_chinese
      if self.show_chinese:
        _chinese('仿真试验台', heading=True)
      imgui.PushTextWrapPos(0)
      imgui.TextUnformatted(f'Workspace: {WORKSPACE_DIR.name}')
      imgui.PopTextWrapPos()
      if imgui.BeginItemTooltip():
        try:
          imgui.PushTextWrapPos(imgui.GetCursorPosX() + 270)
          imgui.TextUnformatted(_short_path(WORKSPACE_DIR))
          imgui.PopTextWrapPos()
          self._translation('保存文件触发热重载')
          imgui.TextUnformatted('Hot-Reload:\n' + '\n'.join(EDITABLE_FILES))
        finally:
          imgui.EndTooltip()
      imgui.Separator()

      self._parameter_label('随机种子')
      seed_changed, seed = imgui.InputInt('Seed', self.seed)
      if seed_changed:
        self.seed = max(0, seed)
      self._parameter_label('下落高度')
      height_changed, self.drop_height = imgui.SliderFloat(
          'Drop Height (m)', self.drop_height, 0.2, 2.0
      )
      self._parameter_label('物体尺寸')
      scale_changed, self.toy_scale = imgui.SliderFloat(
          'Scale', self.toy_scale, 0.5, 2.0
      )
      if seed_changed or height_changed or scale_changed:
        self._send_config()

      if imgui.Button('Drop Again'):
        self._send_config()
      self._translation('重新投放', inline=True)

      t = self.telemetry
      if t.settled_at is None:
        imgui.TextUnformatted(f'Moving...  t = {t.sim_time:.2f} s')
        self._translation('运动中', inline=True)
      else:
        imgui.TextUnformatted(f'Settled  t = {t.settled_at:.2f} s')
        self._translation('已稳定', inline=True)

      imgui.Separator()
      if imgui.Button('Bake to scene.xml'):
        self.viewer.send_to_sim(user_messages.BakeEvent())
      if imgui.BeginItemTooltip():
        try:
          self._translation('导出并锁定场景')
          imgui.TextUnformatted('After baking, change parameters in scene.xml.')
        finally:
          imgui.EndTooltip()
      self._translation('固化场景', inline=True)
    finally:
      imgui.End()


_GLYPH_SIZE = 20


def _chinese(
    text: str, *, heading: bool = False, frame_aligned: bool = False
) -> None:
  """Draw antialiased label glyphs on Studio's streamed ImGui draw list."""
  pos = imgui.GetCursorScreenPos()
  size = max(18, round(imgui.GetFontSize() * 1.15)) + (4 if heading else 0)
  line_height = max(size, imgui.GetFrameHeight()) if frame_aligned else size
  top = round(pos.y + (line_height - size) / 2)
  pixel = size / _GLYPH_SIZE
  draw = imgui.GetWindowDrawList()
  color = imgui.GetColorU32(int(imgui.Col.Text))
  rgb = color & 0xFFFFFF
  alpha = color >> 24
  for index, char in enumerate(text):
    left = round(pos.x) + index * (size + 1)
    for x, y, width, height, coverage in _GLYPH_RECTS[char]:
      draw.AddRectFilled(
          imgui.Vec2(left + x * pixel, top + y * pixel),
          imgui.Vec2(left + (x + width) * pixel, top + (y + height) * pixel),
          rgb | ((alpha * coverage // 7) << 24),
      )
  imgui.Dummy(imgui.Vec2(len(text) * (size + 1), line_height))


def _glyph_rectangles(bitmap: str) -> list[tuple[int, int, int, int, int]]:
  """Merge runs of equal opacity on adjacent scanlines."""
  pixels = zlib.decompress(base64.b85decode(bitmap))
  rectangles = []
  active = {}
  for y in range(_GLYPH_SIZE + 1):
    row = pixels[y * _GLYPH_SIZE:(y + 1) * _GLYPH_SIZE]
    runs = set()
    start = 0
    for end, coverage in enumerate(row + b'\0'):
      if end == 0 or coverage == row[start]:
        continue
      if row[start]:
        runs.add((start, end - start, row[start]))
      start = end
    for (x, width, coverage), top in active.items():
      if (x, width, coverage) not in runs:
        rectangles.append((x, top, width, y - top, coverage))
    active = {run: active.get(run, y) for run in runs}
  return rectangles


# Each glyph contains a 20×20 coverage grid (0–7), compressed with zlib and
# encoded as Base85. Source: Noto Sans CJK SC Regular, see NotoSansCJK-OFL.txt.
_GLYPH_BITMAPS = {
    '下': 'c$}S%NeTck2m`em^Zy^W(1oIx(wt;4i^!vbNg-lBMXbZlyV6R;J0n_Q2tte3NiTT{MoVn0y{mSwX7Bgre|D<_z(E1U',
    '中': 'c${NkfC6S_1`NQ)O1c;$I~o9sv9f>w8ylEng@`dD>t&&h7*@A1g8&;Fm;$?nft3kaFB1!eVL+-F5&!@@MFNf',
    '件': 'c$~$JQ3}8?2t%VbdjA_wi(6Z^{{@2ZNDPot!FHx32Gjr_i&+SUpUl}FM@)idWiy%Iy!fMHjIOS3CI}7PSUw_Qjy*>q@BOu#Olz=rtr=rev#;(i?4=7<;sUA',
    '仿': 'c${sJSrP;x2t#Fwx&MtD1be8O&WDsw0?1k+l{}YKI1>5@C1)jI{}@rxFw>kvl4Y>e%n2(6Ls^CPI*orUoH$GgPvr~bGVV~%P|Rw`J(=@dwhz_`9PGC3a9ICY29xfm)R&=GV|PUel$Mxy_qvjuDnX#@TMtt90_6',
    '体': 'c$|%pSq{V?3`4Ux@%?W+387`w{?tMQp0XH3O4ggG%aKt#_=HiUJeks8tkS#{T)|gb2>(^tN$gT`3<$Vc1_OIQB*u_)o08CBiJCjdbsHnI4%2GdAoH+(N;A6#LV~7UsET=1q7JbQTdbCe`Xx03%}mAbxsN~i%3k^bhwlR>',
    '保': 'c${UANdmwi2m=u%`Tvj0R=b#k;s_>+xOB)Nn69ltN}aS4c(=*yQdSj{`e%cXKeJ-(V9X0RQ@9vQ9J~QN$JvF+$s|}mg&o>i#wCf^n^jB_ui5;d=fQe2rMZXRHVcKq*L$~bpv>acNH*%79Go1F?<e!23(Ob;Z~',
    '出': 'c$~G*I}(5}2t`p6@?ifvRz4aSE%g>*I29qvnCX$AZs2W<;ihZb(hm&dOvK*XT4B=@iCI68H_vkHH6Xv3!qOaWXodCgV%7l=^#a@',
    '动': 'c${sITNVN_2t#=U*#C|t(9sz+A3ZcQ^dfSTs{E*Mdb#quhn3yDN7lcLtX1-_BL^yg%xAlLD7rB7a%*)-FOq}24yv(;V98GSH0AP0z$qKcxDs>BHE|xR_X;}5^t2+Hr?D`9&7^8lW4IWd$7*LcknRJvlo0G{Z&@cjGfe*K1!8Oi7X',
    '化': 'c${U>K^DXy2m{anlHC8sqhhOe*!g`J5EvB(nBgo_0LjZz_?oM2i!#nrS<HJh<!dfh=Qa~<W|EH?H3y>nvEJd8<5;F@T)9~dd2BMwDV;MjEqfAgL&md**9+V;k8%GkE~|`nRTg6Qsy|qUHYkg}zm6XbAp*M',
    '发': 'c$`&GM*_eg3^EJ;|KldcRSqhMf{wA^nuBaMB9hU^Q0mqgMXk(Rv|3oRKx?Qu*hH4?53e0BFnr;}_)R<jwQ(Ejxh)<Wq+s_7V>AJ_Bt({#H%UOr0crOuX`4?#M$Q8goZryf)8(lIVdv4w=($j2!DSBE>aUL5`o#x+Z38U',
    '台': 'c$}?|F%G~m2m@mr;Qv3a5KTbI(xJB?4kW`E2{BISJe9ac>ANtCqSmBk11q`bCDjFhh>+^`s=_S8I7v#ZMmJrqLq{si2G$P^F1N43KdxfSeapRg0QiFfz5',
    '固': 'c$|fhTMob=2n5-s!u@YtAJn30>U>}_SyT}D0A&Lrbj!w^&9UbhM|Pzgo%-Z@99S`H7613Cs#z^~9paC!*`YU{owi50x`68(LAcQu=x`e&heXc_w!Mqo8ixb&',
    '场': 'c${sIQ4+*32trX5?|<XfG)=d&%U9+pNC24QM<Kv-%OA!CRK<ranac5ICT%p1%zm)a@M4yC)bUy!<;e?DVv5SI8`fq8UMvMK8+;hM+uX04d9SeDz7mF&DrP)u!@>S!^xn9;^F&%{clG6BO$FR2_VptU@`!7470xlbuEu}#0jD_wHv',
    '子': 'c$~G5K@I>R2m^r%{r``5jUEI|+{@01Oq!;M9I+K0jtMO}kSHZ!ST^c(y@f<P_C>2h8wBUk>blPNzCWA+i0a-|`?rY)`V#^+',
    '存': 'c$}4xNe;vy3<SN={r?}2F*q85a!6eeg_jm0g}Ph>Z^!X}8$8HYkA#SaJ=u7#07RRuJj<fT#mY9vs!g1zLIv$<Sdmh-i@hpUv>P29W;DZutV1iEX{E(Vz7n6kU!A+-bopm6dF2Ov3<Cu',
    '定': 'c${UBSrUXW2nECTxc`l1i8Cbjhe{W|0@i9sY2A?PD7b;|kLVY_kaSD~ZbxTsyEn4Z(h)8Dhav0gPk?&;GV%dC=2d*1WeI2^+tpfdB)gma`)`b*my3%?40<?=<<xCD&1IG#c7PSpwr|Ozt;TH!4{qB78U',
    '寸': 'c$}S(Q3}8?2t$pD_5L>=Ww7Ebh3)-_Az-4}0)oBq^lzFkn4H5b8++gW2Gljr=vkQR`Ql!RhB0~%4*cnR&?qvp{#3KQtO7iy3#J+Y@c',
    '导': 'c${sJSq{J;2nAUL?tkObNLjS=Vd5b0BETOc9p27lCAPv*HKk)p(si;I8+6V4ZfaUtOrypPJmSZO@yNsvpC@*(2eRVqbx=b#_sYuw?xe#3f`0%T&ur`~<qTXrx^)8|',
    '尺': 'c$~G6NfN*y2n5;r|BoXSD#l#X2bXpPOMp*EI+%{VL*;Pa`OV#Z#f1mvF*26BN`P8U=(3$DRDK25Il4~A)hdE~mdj;HYNgRU|H}FkMlvGG(4p6U@&Got0)_',
    '已': 'c$|&SSq{J;2t`q*C;Q)Vqs3Z+iQdl>M2L1tiaW8Vtj>j{ra_9a>!m?w_F28<xG%aewQBIOH(A3l@bBq6q3OUDzvxP6-vbY80+s',
    '并': 'c$}S3K@tEl1Y-sN|M9k4ReIbUGA3yeL_{nU0PpH?>>^!)FJCPsV%PSJWk506d@@h-g6!VUYH>#V)&zh$KDZ7Vy4`cF<!JpPQ`I<bP&JDa6iqXF=CXagvfug8=3aOKTy6r>',
    '度': 'c${^RSq=j+2t$d%aQ_?E1L-Us^?eY<N({zqvtrpVtKzyKhRiu#npZw)?Q#pu-_}sAeLcOL%u0%*Mr&}73KvC{KYwGid3V<q2j5!0G8q$fqkWSG+2KHq?d+u?yA$_5Fq0E}v^@gLi+hE#^H4So$Wk`tScEB~WABp5_h{k++|&cE',
    '投': 'c${sJTNVQ$2tx^vu>T!5GGnK<<pcE|A^|f)+D~{xIk=(@mYtd8$+(k_ELFJG!$5YEY0RhY*5>_zyKklr*Hxm;BEJ23dhJ+JL`e|MA#4dC(EjdN*G!ncm?qwF%&RB*oOju2;$)_QV4n=ZmVq4V@-lu3hIPd3GUVhc(9Zd1>xvhp5d&!',
    '放': 'c${rdNe;v?2xE!i|39u-GMz&$Rj3Yl5fL$yhVLw#n3?D0G;M}2VFdW8c<S9*K#*vts0Or=K_d9aRbX7(BE|>3C&BZd4@xdPk#t-i(6)6L=|&Ay?7BWzu4nsrdTzavZH`&vui50mUF%AB53faQYQ&j%Bg+n!p}g)#h#kJ8sFGwVRyH09Hkm`d@BpG218D',
    '文': 'c${UBK^DXy2t$ELa{n98P;G1FuXqp=(QM+w?ZlO>XQ?iXjHgz^4FHLSs=B1Otz3BbN6%S8zh@U@e@>JFn_Dr2XqTkK^APA0Fn7ssGgw~vzv5Y=7;7}UWxkJ<Ze#nS(&ia8`2q120(k',
    '新': 'c${UBSrP;x2tyNDa{n6-pw;bE^O4dQ77+lJ;S)=1A84LQz}#I~f{^Oawns-sK+d;v96(pw?w0n?>b}IAO|MkMQcmk2yyr#<b<90!SG9T%eDf}r6>8zjKvqTx`%Q=S2DRsY&t`2`mCR-zowR1Pc0SC`29!UnXzcF17~SSS$ItJVPy7JjMgxE',
    '景': 'c$|HYTM~dE3<LX2?|)-KEL3FNABLqQKy*aCpu-tt0!wF;_;ugAih`DM&RZSC28d*bM@fM*%F}pAI>~TZ?l5<6ftuG#h}?;NzE}e?oW=NuMYNR}zRpFt*E|z#b|${K0Q=nooB',
    '机': 'c${U>OAdfA2n5jKH{AcmQrae{EKGcsDF^^&_>~j=WtF}xyW(vtfo-Z9RF!FYdxnWfvL4f_JHL5#MW%i&nJJKI#-LYXA3jE_`4~FPa?LDa)qiZo^d5VevWn(;r5|&<`|h|lzeeI%T=RVlYpmP58!Cbf`Tup`0fnpsEd',
    '热': 'c${@mixPt{49W}m|36+5_0-$eo~6=2NzKeM&2Bgb@Pt2H0Td8bWL2#`n<LPm2I8${J@mctFOF2CD=#h~sUj%(#c}K#y>ItU@w!885p`If9ORBn8p5ot`ViW*p`KH~u;}m5h<oOD>mK{(>a0^XeU-MpCfD$(iN<x!v#)JrRYy3~EV*xIzs3iW1_Lb',
    '物': 'c$`&G2@V7?2*UgSKVGnNt!X@n3Kal6=wR!QIkFXxU$e1Ob-rzLI()*80Wnb>ft=fL<!zJRdP%HfXPMeK##ty~;5LMU2(4B{)DknR!llfOWTr(2vm%MB%>^eoPb5TQ+au{+qLR$z!^FLh@_=f6^}%=vZoA!c5o<Au{l&Uf)pfDOnnO`F`N3Svs@^01+Yj_R1CI',
    '真': 'c$}4xNfH1d2m{do`Tvhc1(%xTFnz!jB0@xx3VC3@b+v#@QALUdv=k*uJJfN^=kx_vZheWJ^K5TNU9@WG|GGJv+L1$I-?KPxcrJ#B*y|PLFv{o{4it1LdFkw4VZ;Ue#qY)i*K`At',
    '种': 'c$}q=TMoof2tq{^_rK$MAJg<U{Tn`vISGhnQ<#%(TVP0Yt5_seCE{SDYp*wJP3Eo29=I9mr!+_-P+kNoflRZAC`EYr${Vb&l+fOT4eyIl3dPApjkL$zP8(hNW{{Pnx=V5OODr#GuKmaJH+(SrkG*vP;!gu(',
    '稳': 'c$`g80S?442r5<d|35yky=E-yG76%uWo*B>9<Z}oWD&wp(cKi4J&2J3R)r5;;JWo2BfydUx#|mwAlb#hJ}7f3j(i?+KH2JQf4yp~or!~^lY*~>>t%LS@ax^JXD{c5gY8iGlv^9_!xKZL#90kgt}M?pbCAB2^FN;I^~Pjpj?i3CMQ9>G+#Pt4nw)Rfui=Xy0LlZo',
    '落': 'c${TW0S?3<2!kT@|36+4cgt-}gjh=f%>-XQ$qw8dgrWyK>N)vBNd_PoidgJ8Hl|v$6`&u##popMaT~H)dT@GsHnr7RzTI|Vh7>-ORST9XP{L!kGm1>yi$tGdI+7LlJX&T}7CS?t@Ee6^52l%PKEJUGt9#6NddKv|n~S+UezVx-{{23<0QbiOod',
    '触': 'c${sJ3l78}2t@hKaQ_?ch)q-5MU41_z-VTkc3Ip}^*3Sz@PkEHqE7~DLjahHSZT;qsuKlPb(ph><-xR6iI`=lG3;Q*f2_6mVx?<{RTLx6+TOOA%O|{NemslSI$g4+_F^2l_GHsz^&b{l(*|pl#iY2Uuu_pb^-Jj}^WAd5*M2FS1RM',
    '试': 'c${UB3lhX22tx@UbN?GJAnocjGg^4s7!^6BCfLQo!<?XYwdPx_@W9z=%*MNfi?*Dq_WT4Mf*>V514iv`uS}My(&1owtlBE!V(LLR&@LCvY(oFC6<-$X&tSzAd0~mYBmJ`_t-|!#*;$Tdb%SV+G|nuBc`f!a?~|6|jeY9}Mur0N',
    '载': 'c$`&G3kn562r5gv|BYWCmVGNsfuuQ^4brCu?1fiM6HU2<>L4QxwImvqU52xef3(AWq%T$)iZKAS?UK}aq<Umrf~?{oqK-EtD;F5<377_Ls&br77BCMT3F0>lOsd=JJsl@uJ*m&hTbwf%vp31r6E%NqNtW1g;O?T-i~P~HuhdbRx0l;1LHa-TiytW?1NQ',
    '运': 'c${sJQ4Rzl2t%ntd;c3R!aCz5z7Jw*p^Dj!u?ofpOHyQ=+C=%pwBn(fLB9^YFyp}BiFqD#d;^eDc~>HyMs>|}&5uTAapBO)mN)TgsP_ZjSEYrx!V<n3!+qukM#pUbe^UKcp@5w*U4x=G5roC)4|hZ+#dRY;NJ|4Q',
    '重': 'c$|Gu+ZMne2r?D?|398qTf6g+9ukQ}PH1XvG-mD&kP$&29DpQA)h1UEr#^0A?HwRyqcvF;wXYYOYA%j3IbR;WbIjKu`gzP@dEkf3RIFgV@GFNXuskyQ{Feebs(xsJs}^}@56BxfG8+T`',
    '锁': 'c${sJL6*ZX2t$z&aQ_=uI9_C?)gpoaKn5a$j7KQkC|dh<j^X*cY?36Z56eDfvmz#!bsEX3<)F+|>pOWL0PF&;U8Yu1bF~Gk>8hyWO7pax_EJEI{LgllWt65QyqVeqcK>0oUe32){$O7D#n?gQq`b_tm50|ZF7(_JmIGuT2lkw6$_ZNc##!-8AKKdkhX',
    '随': 'c${re0S*H(2vR})|Br{QTQ1v3Qw<fxnmrJ)F@?>GH=;?MDT<~py`#)KRMBtva5|yvBOM}@Gt?zqxLltRzS7grM`vC&(JyCAWU`_Wfqu^g)!(~hbvY}{9Diypm!t4qm*i?=27YNB3P1hy0aZR6XWh%ixWTc$`<gW;8GmP+!{L4}<OQ&QcmWv41KI',
    '验': 'c$|e$Q4Ym02vX5{{~JHhZrR@>OIrz`&g_GXy^+Ec(U;328hW0tk7)$i(YbZ8Zf6L^4@r%a!<2i9i>9$c;O(OcB}EH~UJl3n?dKXw^W0gNV(K7JJJMkjpXhdeR$$cK#Y7w^BhL~jg;uJUw)E;QfE)uoAeqlExeimngQ{(X<}p*zirqpOOP-VV4?mI=14a',
    '高': 'c$|HZTMob=2n2a8-2cWk7An@X^R-U0L?B93=)keE+KopBC4#@Ob4G$#JPw?oxk?s)U2ar!XJ`&s12LTvOET6fr*W?^-p$R)vb)*T-R1txiPulX%B^F5p6UYIVgsN',
}
_GLYPH_RECTS = {char: _glyph_rectangles(mask) for char, mask in _GLYPH_BITMAPS.items()}
