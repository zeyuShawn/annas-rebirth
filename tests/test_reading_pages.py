"""Offline checks for the generated multi-page and standalone reading editions."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest
from urllib.parse import urlsplit, unquote
from bs4 import BeautifulSoup
from sites import SITES

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT/"docs"
PAGES = ["index", "status", "catalog", "community", "save-anna", "about", "offline"]

class ReadingPagesTests(unittest.TestCase):
    def read(self,name):
        return BeautifulSoup((DOCS/(name+".html")).read_text(encoding="utf-8"), "html.parser")

    def test_generated_pages_are_reproducible(self):
        paths=[DOCS/(p+".html") for p in PAGES]+[DOCS/"catalog-edition.json"]
        before=[p.read_bytes() for p in paths]
        subprocess.run([sys.executable,"docs/reading-build/build.py","README.md"],cwd=ROOT,check=True,capture_output=True)
        self.assertEqual(before,[p.read_bytes() for p in paths])

    def test_navigation_and_links_resolve(self):
        for name in PAGES:
            soup=self.read(name)
            ids=[e["id"] for e in soup.select("[id]")]
            self.assertEqual(len(ids),len(set(ids)),name)
            self.assertFalse(soup.select("script[src],link[rel=stylesheet]"),name)
            self.assertNotIn("独立阅读版 · 无需 GitHub 登录",soup.get_text())
            self.assertNotIn("公开知识目录 · 正版授权借阅",soup.get_text())
            for a in soup.select("a[href]"):
                href=a["href"]
                u=urlsplit(href)
                if u.scheme:
                    self.assertEqual(u.scheme,"https",href)
                    self.assertEqual(a.get("target"),"_blank",href)
                    self.assertIn("noopener",a.get("rel",[]),href)
                else:
                    target=DOCS/unquote(u.path) if u.path else DOCS/(name+".html")
                    self.assertTrue(target.is_file(),href)
                    if u.fragment:
                        self.assertIsNotNone(BeautifulSoup(target.read_text(),"html.parser").find(id=unquote(u.fragment)),href)

    def test_offline_retains_all_sections_and_sources(self):
        soup=self.read("offline")
        for section in ("home","status","catalog","community","save","about"):
            self.assertIsNotNone(soup.find(id=section))
        self.assertEqual(len(soup.select("article.source")),len(SITES))
        self.assertEqual(len(soup.select("#status-rows tr")),len(SITES)+len(json.loads((DOCS/"historical-watch.json").read_text())["legacy"]))
        self.assertIn("保护专题",soup.get_text())

    def test_current_community_citations_render_without_raw_markdown(self):
        soup=self.read("community")
        for story in soup.select(".story"):
            self.assertNotIn("**",story.get_text())
        # Today's checked institutional citations are kept. Unscreened discussion URLs
        # are never turned into links inside story body.
        story_urls=[a["href"] for a in soup.select(".story a[href]")]
        # Only the current COMMUNITY_WATCH block is rendered, not the catalog
        # or archived observations. Check every current vetted institutional citation.
        source=(ROOT/"README.md").read_text().split("<!-- COMMUNITY_WATCH:START -->",1)[1].split("<!-- COMMUNITY_WATCH:END -->",1)[0]
        evidence={a["evidence"] for a in json.loads((DOCS/"archive-catalog.json").read_text())}
        hosts={"blogs.loc.gov","www.loc.gov","guides.loc.gov","lil.law.harvard.edu"}
        expected={u for u in re.findall(r"\]\((https://[^\s)]+)\)",source)
                  if u in evidence or urlsplit(u).hostname in hosts}
        self.assertTrue(expected, "Current digest must have a verified institutional citation")
        self.assertEqual(expected,set(story_urls))
        self.assertFalse(any("reddit.com" in url for url in story_urls))

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_filter_paid_and_subscription_matches_real_catalog(self):
        soup=self.read("catalog")
        records=[{"name":x.select_one("h3").get_text(),"fee":x["data-fee"]} for x in soup.select("article.source")]
        program="""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const records=JSON.parse(fs.readFileSync(0,'utf8'));
const context=vm.createContext({document:{getElementById(){return null},querySelectorAll(){return []},body:{dataset:{page:"catalog"}}},URLSearchParams,location:{search:"",hash:""}});
vm.runInContext(fs.readFileSync('docs/reading-build/filters.js','utf8'),context);
const matches=records.filter(r=>context.feeMatches(r.fee,'paid')).map(r=>r.name);
for(const name of ['JSTOR','British Newspaper Archive'])if(records.some(r=>r.name===name))assert(matches.includes(name));
assert(context.feeMatches('开放专区免费／订阅','paid'));
assert(context.feeMatches('部分付费','paid'));
assert(!context.feeMatches('完全免费','paid'));
assert(!context.feeMatches('部分付费','订阅'));
"""
        subprocess.run(["node","-e",program],cwd=ROOT,input=json.dumps(records,ensure_ascii=False),text=True,check=True,capture_output=True)

    def test_community_renderer_rejects_unsafe_links_and_markup(self):
        code="""
import runpy,sys
sys.argv=['docs/reading-build/build.py','README.md']
m=runpy.run_path('docs/reading-build/build.py')
print(m['inline']('**官方** [LOC](https://blogs.loc.gov/) [evil](https://evil.example/) [fake](https://blogs.loc.gov@evil.example/) <script>alert(1)</script>'))
"""
        result=subprocess.run([sys.executable,"-c",code],cwd=ROOT,check=True,capture_output=True,text=True).stdout.splitlines()[-1]
        self.assertIn("<strong>官方</strong>",result)
        self.assertIn('href="https://blogs.loc.gov/"',result)
        self.assertNotIn('href="https://evil.example/',result)
        self.assertNotIn('href="https://blogs.loc.gov@',result)
        self.assertNotIn("<script>",result)

    def test_identity_and_protection(self):
        home=self.read("index")
        self.assertIsNotNone(home.select_one("svg.hero-graphic"))
        self.assertIn("保护专题",home.get_text())
        self.assertIn("保护专题",self.read("save-anna").get_text())
        self.assertIsNone(home.select_one("#status-rows"))

if __name__=="__main__":
    unittest.main()
