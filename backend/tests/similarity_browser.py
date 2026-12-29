"""Browser QA for a disposable API. Uses built assets, no real user profiles."""
import os
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect


class Assets(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        dist = (Path(__file__).resolve().parents[2]/"frontend"/"dist").resolve()
        asset = (dist/urlsplit(self.path).path.lstrip("/")).resolve()
        if not asset.is_relative_to(dist):
            return self.send_error(403)
        if not asset.is_file():
            asset = dist/"index.html"
        data = asset.read_bytes()
        if asset.suffix == ".js":
            data = data.replace(b"http://127.0.0.1:8000",self.server.api.encode())
        self.send_response(200)
        self.send_header("Content-Type",{".js":"application/javascript",".css":"text/css",
            ".html":"text/html",".svg":"image/svg+xml"}.get(asset.suffix,"application/octet-stream"))
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def check_browser(client, password, path, url, update, revoke, coding=None, live=None):
    origin = os.environ["CORS_ORIGINS"]
    preflight = client.options("/login", headers={"Origin":origin,
        "Access-Control-Request-Method":"POST","Access-Control-Request-Headers":"content-type"})
    assert preflight.status_code == 200 and preflight.headers.get("access-control-allow-origin")==origin
    api = str(client.base_url).rstrip("/")
    assert api.startswith("http://127.0.0.1:") and urlsplit(api).port not in (8000,5173)
    dist = (Path(__file__).resolve().parents[2]/"frontend"/"dist").resolve()
    build = "Build the website for these tests first: set VITE_API_URL to http://127.0.0.1:8000, then npm run build"
    assert (dist/"index.html").is_file(), build
    assert any(b"http://127.0.0.1:8000" in f.read_bytes() for f in (dist/"assets").glob("*.js")), build
    exam = path.split("/")[2] if path else None
    errors = []

    def serve(route):
        if route.request.url.startswith((api+"/",origin+"/")):
            return route.continue_()
        return route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True, args=["--no-proxy-server"])
        print("SIM launched Edge")
        def login(uid, company=False):
            ctx = browser.new_context(service_workers="block")
            ctx.route("**/*",serve)
            page = ctx.new_page()
            page.set_default_timeout(7000)
            page.on("pageerror",lambda err: errors.append(err.name))
            def response(r):
                if r.status >= 500 and r.headers.get("x-simulated") != "1":      # A test may simulate a pending update.
                    print("SIM server failure",r.status,urlsplit(r.url).path)
                    errors.append(r.status)
            page.on("response",response)
            page.goto(origin+"/signin")
            page.locator('input[type=email]').fill(f"user{uid}@recruito.com")
            page.locator('input[type=password]').fill(password)
            page.locator('button[type=submit]').click()
            page.wait_for_url(origin+("/company/dashboard" if uid < 3 or company else "/dashboard"))
            return page

        if live:
            live(login, origin, api)
            browser.close()
            assert not errors, errors
            return
        if coding:
            from coding_browser import check
            check(login,origin,api,coding)
        p = login(1)
        print("SIM browser signed in")
        p.goto(origin+"/company/assessments/"+exam)
        button = lambda label: p.get_by_role("button",name=label,exact=True)
        button("Review submissions").click()
        p.get_by_label("Coding problem").select_option(url.split("/")[-1])
        button("Run comparison").click()
        history = p.get_by_label("Comparison history")
        pair = p.get_by_label("Submission pair")
        expect(history.locator("option")).to_have_count(1)
        first = history.input_value()
        expect(pair).to_contain_text("Review first")
        expect(p.get_by_text("Normalized patterns 100%",exact=False)).to_be_visible()
        assert p.locator("pre").count() == 0
        button("Compare matched regions").click()
        expect(p.locator("pre").first).to_contain_text("best")
        expect(p.locator("pre").nth(1)).to_contain_text("peak")
        expect(p.get_by_text("Lines 1",exact=False).first).to_be_visible()
        assert "hidden-sentinel" not in p.locator("body").inner_text()
        button("Hide excerpts").click()
        expect(p.locator("pre")).to_have_count(0)
        expect(pair.locator("option")).to_have_count(3)
        for lang in ("java","cpp"):
            label = next(x for x in pair.locator("option").all_text_contents() if lang in x)
            pair.select_option(label=label)
            expect(p.locator("pre")).to_have_count(0)
            button("Compare matched regions").click()
            expect(p.locator("pre").first).to_contain_text("best")
            expect(p.locator("pre").nth(1)).to_contain_text("peak")
            assert any("class Main" in block for block in p.locator("pre").all_inner_texts()) == (lang=="java")
        print("SIM browser Python, Java, C++ scores, switching and excerpts verified")
        p.reload()
        button("Review submissions").click()
        p.get_by_label("Coding problem").select_option(url.split("/")[-1])
        expect(history).to_have_value(first)
        button("Run comparison").click()
        expect(button("Compare matched regions")).to_be_enabled()
        expect(history.locator("option")).to_have_count(1)
        update()
        button("Compare matched regions").click()
        expect(p.get_by_role("alert")).to_contain_text("changed")
        expect(button("Compare matched regions")).to_have_count(0)
        expect(p.locator("pre")).to_have_count(0)
        button("Run comparison").click()
        expect(history.locator("option")).to_have_count(2)
        latest = history.input_value()
        assert latest != first
        history.select_option(first)
        expect(p.get_by_text("Historical comparison",exact=False)).to_be_visible()
        expect(button("Compare matched regions")).to_have_count(0)
        history.select_option(latest)
        p.set_viewport_size({"width":390,"height":844})
        button("Compare matched regions").click()
        expect(p.locator("pre").first).to_be_visible()
        assert p.get_by_text("Coding similarity review",exact=True).evaluate(
            "h=>h.closest('section').scrollWidth<=h.closest('section').clientWidth+1")
        print("SIM browser mobile, reload, repeat, stale denial and history passed")
        for uid in (2,4,5):
            other = login(uid)
            if uid > 2:
                other.goto(origin+"/dashboard/company-assessments")
                expect(other.get_by_text("Backend Screening",exact=False).first).to_be_visible()
                assert "peak =" not in other.locator("body").inner_text()
            statuses = other.evaluate("""async ([api,path,url,id])=>{
              const token = JSON.parse(localStorage.getItem('recruito-auth')).state.token
              const detail = url+'/'+id
              const out=[]
              for (const route of [path,url,detail,detail+'?pair=0',url]){
                const r=await fetch(api+route,{method:out.length===4?'POST':'GET',
                  headers:{Authorization:'Bearer '+token}})
                const body=await r.text()
                out.push(/def solve|hidden-sentinel|regions/.test(body)?-1:r.status)
              }
              return out
            }""",[api,path,url,latest])
            assert statuses == [403]*5
            other.goto(origin+"/company/assessments/"+exam)
            other.wait_for_load_state("networkidle")
            expect(other.get_by_text("Coding similarity review",exact=True)).to_have_count(0)
            other.context.close()
        print("SIM browser foreign company and two candidate accounts denied all review operations")
        revoke()
        button("Hide excerpts").click()
        button("Compare matched regions").click()
        expect(p.get_by_role("alert")).to_be_visible()
        expect(pair).to_have_count(0)
        expect(history).to_have_count(0)
        expect(p.locator("pre")).to_have_count(0)
        print("SIM revoked reviewer access cleared report, history and excerpts")
        browser.close()
        assert not errors, errors
