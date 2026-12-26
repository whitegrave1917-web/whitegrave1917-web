import datetime as dt
import importlib.util
import pathlib
import unittest
root=pathlib.Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location("milo",root/"scripts"/"milo.py")
milo=importlib.util.module_from_spec(spec);spec.loader.exec_module(milo)
now=dt.datetime(2026,12,26,5,tzinfo=dt.timezone.utc)
def ev(kind,h=1,payload=None,repo="antonia/project",public=True):
    return {"type":kind,"created_at":(now-dt.timedelta(hours=h)).isoformat(),"public":public,"payload":payload or {},"repo":{"name":repo},"actor":{"login":"antonia"}}
class Tests(unittest.TestCase):
    def check(self,expected,events=(),**kw):
        self.assertEqual(milo.select_state(events,now,**kw),expected)
    def test_all_states(self):
        self.check("overheat",failed_ci=True)
        self.check("release",[ev("ReleaseEvent",payload={"action":"published"})])
        self.check("zoomies",[ev("PushEvent",h=i) for i in [1,2,3]])
        self.check("zoomies",[ev("PullRequestEvent",payload={"action":"closed","pull_request":{"merged":True}})])
        self.check("sleeping",offset=-300)
        self.check("hibernating",hibernate_until="2026-12-30")
        self.check("sick",issue_count=10)
        self.check("content",[ev("PushEvent",1)])
        self.check("hungry",[ev("PushEvent",48)])
        self.check("grumpy",[ev("PushEvent",100)])
    def test_privacy_and_profile(self):
        self.check("grumpy",[ev("PushEvent",1,public=False),ev("PushEvent",1,repo="antonia/antonia")],profile_repo="antonia/antonia")
    def test_override_assets(self):
        for n in milo.STATES:self.assertTrue((root/"assets"/"states"/(n+".gif")).is_file())
if __name__=="__main__":unittest.main()
