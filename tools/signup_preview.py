"""Loopback-only onboarding demo. No Zoho, paid model, email or production access."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
import tempfile

from workspace_preview import build as workspace_demo


def build(folder):
    app = workspace_demo(folder, signup_demo=True)
    from fastapi.responses import HTMLResponse
    from app.api import signup
    from app.integrations.zoho import zoho_mail

    # Only this disposable process substitutes the provider. The deployed backend
    # never imports this tool. Addresses must end in the reserved example.test domain.
    template = signup.PAGE.read_text(encoding="utf-8")
    demo = Path(folder)/"signup-demo.html"
    template = template.replace('id="sample" hidden','id="sample"').replace(
        "Local demo · Use fictional information. Zoho access is simulated.",
        "Local demo · Use an @example.test email and a made-up password. No live services are connected.")
    demo.write_text(template.replace("init();", """
    $("company").value="Maple Trading";
    $("email").value="hello"+Math.floor(1000+Math.random()*9000)+"@example.test";
    $("company-form").addEventListener("submit", e=>{
      if(!/^[-a-z0-9._+]+@example\\.test$/i.test($("email").value)){
        e.preventDefault();e.stopImmediatePropagation();error("Use a fictional @example.test email in this demo.");return;
      }
      sessionStorage.setItem("sample:email",$("email").value);
    },true);
    init();"""), encoding="utf-8")
    signup.PAGE = demo

    def fake_authorization(*,verifier):
        state=secrets.token_urlsafe(32)
        return "/demo-zoho?state="+state,state

    async def fake_exchange(code, *, verifier):
        email=code.lower()
        if not verifier or not email.endswith("@example.test"):
            from fastapi import HTTPException
            raise HTTPException(400,"Only fictional demo addresses are allowed.")
        account=dict(accountId=str(int.from_bytes(email.encode(),"big"))[:250],type="ZOHO_ACCOUNT",
                     primaryEmailAddress=email,emailAddress=[dict(isPrimary=True,isConfirmed=True,mailId=email)])
        return [account],"invented","invented",datetime.now(timezone.utc).replace(tzinfo=None)+timedelta(hours=1)

    zoho_mail.generate_oauth_url=fake_authorization
    zoho_mail.exchange_zoho_code=fake_exchange

    @app.middleware("http")
    async def demo_consent(request,call_next):
        if request.url.path != "/demo-zoho":
            return await call_next(request)
        return HTMLResponse("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Demo · Authorize mailbox</title>
        <style>
        body{padding:18px;background:#f8f4ef;color:#163a32;display:grid;place-items:center;min-height:100dvh;
             margin:0;box-sizing:border-box;font:16px/1.5 system-ui,sans-serif}
        main{background:white;border:1px solid #e1e4df;border-radius:20px;padding:30px;max-width:390px;min-width:0}
        h1{font-size:26px;letter-spacing:-.03em;line-height:1.2}
        strong{overflow-wrap:anywhere}
        small{background:#ffefcd;color:#794610;border-radius:7px;padding:6px 10px}
        button{border:0;border-radius:9px;padding:12px 14px;background:#e8f0ed;color:inherit;font:inherit;cursor:pointer}
        #allow{background:#087959;color:white;margin-right:8px}
        </style>
        <main><small>Local simulation</small><h1>Allow mailbox access?</h1>
        <strong id="mail"></strong>
        <p>This simulates a Zoho authorization screen. No mailbox will be contacted and no messages will be sent.</p>
        <button id="allow">Allow demo access</button><button id="deny">Cancel</button></main>
        <script>
        const email=sessionStorage.getItem('sample:email');
        document.getElementById('mail').textContent=email;
        function back(allow){
         const params=new URLSearchParams(location.search);
         params.set(allow?'code':'error',allow?email:'access_denied');
         location.replace('/auth/zoho/callback?'+params);
        }
        document.getElementById('allow').onclick=()=>back(true);
        document.getElementById('deny').onclick=()=>back(false);
        </script></html>""",headers={"Cache-Control":"no-store"})
    return app


if __name__=="__main__":
    import uvicorn
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8768)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="signup-demo-") as directory:
        demo=build(directory)
        print(f"Fictional data only http://127.0.0.1:{args.port}/signup",flush=True)
        try:
            uvicorn.run(demo,host="127.0.0.1",port=args.port,lifespan="off",log_level="error")
        finally:
            from app.db.database import engine,company_engine
            from app.repositories.workspace_repository import initialize
            for space in initialize():
                company_engine(engine,space.id).dispose()
