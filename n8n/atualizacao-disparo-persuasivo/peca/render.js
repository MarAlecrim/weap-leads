const { chromium } = require('playwright');
const fs = require('fs');
const cases = [
 {k:'amadigi', seg:'Arquitetura e engenharia', h1:'SEU ESCRITÓRIO COM', h2:'ESSA CARA', h3:'NA INTERNET', sub:'Site da <b>Alessandra Amadigi Arquitetura</b>, projetos de alto padrão no Paraná e em Santa Catarina. Feito pela WEAP.', dom:'amadigi.arq.br', dh:290, ph:322},
 {k:'inspirecare', seg:'Saúde e cuidado', h1:'SUA CLÍNICA COM', h2:'ESSA CARA', h3:'NA INTERNET', sub:'Site da <b>Inspire Home Care</b>, enfermagem e cuidado domiciliar, feito pela WEAP.', dom:'inspirehomecare.com.br'},
 {k:'pca', seg:'Consultoria', h1:'SUA CONSULTORIA COM', h2:'ESSA CARA', h3:'NA INTERNET', sub:'Site da <b>PCA Consultoria</b>, com Google e atendimento por IA, feito pela WEAP.', dom:'pcaconsultoria.com.br'},
 {k:'eos', seg:'Advocacia', h1:'SEU ESCRITÓRIO COM', h2:'ESSA CARA', h3:'NA INTERNET', sub:'Site da <b>ÉOS</b>, consultoria para escritórios de advocacia, com atendimento por IA. Feito pela WEAP.', dom:'eos.adv.br'},
 {k:'goldenit', seg:'Tecnologia e indústria', h1:'SUA EMPRESA COM', h2:'ESSA CARA', h3:'NA INTERNET', sub:'Site da <b>GoldenIT</b>, ERP para indústrias de alimentos, feito pela WEAP.', dom:'goldenit.com.br'},
 {k:'trinity', seg:'Igrejas e instituições', h1:'SUA INSTITUIÇÃO COM', h2:'ESSA CARA', h3:'NA INTERNET', sub:'Site da <b>Igreja Trinity</b>, de Curitiba, feito pela WEAP.', dom:'itrinity.com.br'},
 {k:'soreluz', seg:'Indústria e logística', h1:'SUA EMPRESA COM', h2:'ESSA CARA', h3:'NA INTERNET', sub:'Site e atendimento com IA da <b>Soreluz</b>, locação de guindastes, feitos pela WEAP.', dom:'soreluz.com.br'},
 {k:'simplestv', seg:'Comércio e serviços', h1:'SUA MARCA COM', h2:'ESSA CARA', h3:'NA INTERNET', sub:'Site e redes sociais da <b>SimplesTV</b>, sinalização digital, feitos pela WEAP.', dom:'simplestv.com.br'},
];
const b64 = f => 'data:image/png;base64,' + fs.readFileSync(f).toString('base64');
(async () => {
  const br = await chromium.launch();
  const pg = await br.newPage({ viewport: { width: 1080, height: 1350 }, deviceScaleFactor: 1 });
  for (const c of cases) {
    const html = `<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@600;700&family=Plus+Jakarta+Sans:wght@400;600;700;800&display=block" rel="stylesheet">
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{width:1080px;height:1350px;overflow:hidden;background:#0d0a14;font-family:'Plus Jakarta Sans',sans-serif;color:#f4f1ea;position:relative}
.glow{position:absolute;inset:0;background:radial-gradient(700px 500px at 85% 60%,rgba(108,72,214,.45),transparent 70%),radial-gradient(500px 400px at 5% 85%,rgba(76,51,140,.5),transparent 70%)}
.grid{position:absolute;inset:0;background-image:linear-gradient(rgba(255,255,255,.035) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.035) 1px,transparent 1px);background-size:54px 54px}
.top{position:absolute;left:72px;top:64px;right:72px}
.eye{font-family:'Oswald';font-weight:600;letter-spacing:4px;color:#b69cff;font-size:24px;display:flex;align-items:center;gap:18px;text-transform:uppercase}
.eye:before{content:'';width:48px;height:3px;background:#b69cff}
h1{white-space:nowrap;font-family:'Oswald';font-weight:700;font-size:84px;line-height:.98;margin-top:22px;letter-spacing:1px}
h1 .a{color:#b69cff}
.sub{font-size:31px;line-height:1.35;margin-top:24px;color:#d8d2e6;max-width:900px}
.sub b{color:#fff}
.desk{position:absolute;left:250px;top:570px;width:770px;border-radius:16px;background:#1d1828;box-shadow:0 40px 80px rgba(0,0,0,.6),0 0 0 2px rgba(255,255,255,.08);overflow:hidden}
.bar{height:38px;display:flex;align-items:center;gap:8px;padding:0 16px;background:#262033}
.bar i{width:12px;height:12px;border-radius:50%;background:#4a4258;display:block}
.url{margin-left:14px;flex:1;height:22px;border-radius:11px;background:#151120;color:#a89fbb;font-size:13px;display:flex;align-items:center;padding-left:14px}
.desk .shot{height:350px;background-size:cover;background-position:top center}
.phone{position:absolute;left:70px;top:640px;width:300px;border-radius:44px;background:#08060c;padding:12px;box-shadow:0 40px 90px rgba(0,0,0,.7),0 0 0 3px #2c2638}
.phone .scr{height:440px;border-radius:33px;background-size:cover;background-position:top center;position:relative}
.phone .scr:after{content:'';position:absolute;top:10px;left:50%;transform:translateX(-50%);width:92px;height:24px;border-radius:12px;background:#08060c}
.tag{position:absolute;font-family:'Oswald';font-weight:700;font-size:28px;letter-spacing:2px;background:#b69cff;color:#120c22;padding:8px 20px;border-radius:10px;box-shadow:0 10px 24px rgba(0,0,0,.4)}
.foot{position:absolute;left:72px;right:72px;bottom:56px;display:flex;justify-content:space-between;align-items:flex-end}
.dom{font-size:30px;color:#e9e4f3}
.dom small{display:block;font-size:22px;color:#b69cff;font-weight:700;margin-bottom:6px;letter-spacing:.5px}
.logo{font-weight:800;font-size:56px;letter-spacing:-1px;color:#fff}
</style></head><body><div class="glow"></div><div class="grid"></div>
<div class="top"><div class="eye">Case WEAP · ${c.seg}</div>
<h1>${c.h1}<br><span class="a">${c.h2}</span> ${c.h3}</h1>
<div class="sub">${c.sub}</div></div>
<div class="desk"><div class="bar"><i></i><i></i><i></i><div class="url">${c.dom}</div></div><div class="shot" style="${c.dh?`height:${c.dh}px;`:``}background-image:url(${b64(c.k+'-desktop.png')})"></div></div>
<div class="phone"><div class="scr" style="${c.ph?`height:${c.ph}px;`:``}background-image:url(${b64(c.k+'.png')})"></div></div>
<div class="tag" style="left:880px;top:925px">SITE</div>
<div class="foot"><div class="dom"><small>+15 anos · +1.740 sites no ar</small>${c.dom}</div><div class="logo">WEAP</div></div>
</body></html>`;
    await pg.setContent(html, { waitUntil: 'networkidle' });
    await pg.evaluate(() => document.fonts.ready);
    await pg.screenshot({ path: `/tmp/claude-0/img/${c.k}-case.jpg`, type: 'jpeg', quality: 88 });
    console.log(c.k);
  }
  await br.close();
})();
