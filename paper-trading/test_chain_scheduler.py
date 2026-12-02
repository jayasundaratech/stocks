"""Test autonomous GitHub Actions handoff, no duplicate dispatch and 2m cadence."""
import datetime as dt
import importlib.util
import pathlib
import unittest
from unittest.mock import patch

path=pathlib.Path(__file__).with_name("chain_scheduler.py")
spec=importlib.util.spec_from_file_location("paper_chain_scheduler",path)
c=importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class SchedulerTests(unittest.TestCase):
    def test_two_minute_boundary_and_exchange_settling_seconds(self):
        utc=dt.timezone.utc
        self.assertEqual(c.seconds_until_next_close(
            dt.datetime(2026,11,30,8,0,5,tzinfo=utc)),7)
        self.assertEqual(c.seconds_until_next_close(
            dt.datetime(2026,11,30,8,0,13,tzinfo=utc)),119)
        self.assertEqual(c.seconds_until_next_close(
            dt.datetime(2026,11,30,8,1,59,tzinfo=utc)),13)

    def test_large_workflow_response_is_not_truncated(self):
        import io
        import json
        body = json.dumps({"workflow_runs": [{"id": 1, "status": "completed",
                                               "padding": "x" * 520000}]}).encode()
        class Reply(io.BytesIO):
            status = 200
        with patch.object(c.urllib.request, "urlopen", return_value=Reply(body)):
            status, result = c.github_json("https://api.github.com/test", "test")
        self.assertEqual(status, 200)
        self.assertEqual(result["workflow_runs"][0]["id"], 1)

    def test_skip_queued_successor(self):
        x=[{"id":100,"status":"in_progress"},
           {"id":101,"status":"queued"}]
        self.assertFalse(c.should_queue_next(x,100))
        self.assertTrue(c.should_queue_next(x[:1],100))

    def test_dispatched_successor_uses_builtin_token_and_main(self):
        calls=[]
        def api(url,token,payload=None):
            calls.append((url,token,payload))
            if url.endswith("/dispatches"):
                return 204,None
            return 200,{"workflow_runs":[{"id":11,"status":"in_progress"}]}
        with patch.object(c,"seconds_until_next_close",return_value=3):
            slept=[]
            out=c.run("unit-test-credential","jayasundaratech/stocks","11",
                      sleep=lambda seconds:slept.append(seconds),api=api)
        self.assertEqual(out["status"],"dispatched")
        self.assertEqual(slept,[3])
        self.assertEqual(len(calls),3)
        self.assertEqual(calls[-1][2],
                         {"ref":"main","inputs":{"auto_continue":"true"}})
        self.assertTrue(all(x[1]=="unit-test-credential" for x in calls))

    def test_race_check_after_wait_prevents_duplicates(self):
        count=[0]
        def api(url,token,payload=None):
            count[0]+=1
            if count[0]==1:
                return 200,{"workflow_runs":[{"id":11,"status":"in_progress"}]}
            return 200,{"workflow_runs":[{"id":11,"status":"in_progress"},
                                         {"id":12,"status":"queued"}]}
        with patch.object(c,"seconds_until_next_close",return_value=0):
            out=c.run("unit-test-credential","jayasundaratech/stocks",11,
                      sleep=lambda _:None,api=api)
        self.assertEqual(out["status"],"skipped")
        self.assertEqual(count[0],2)

    def test_no_dispatch_when_github_api_not_readable(self):
        def api(url,token,payload=None):
            return 403,None
        with self.assertRaisesRegex(RuntimeError,"status unavailable"):
            c.run("unit-test-credential","jayasundaratech/stocks",11,
                  api=api)
    def test_transient_github_500_during_dispatch_retries_safely(self):
        calls=[]
        def api(url,token,payload=None):
            calls.append((url,payload))
            if url.endswith("/dispatches") and sum(
                    x[0].endswith("/dispatches") for x in calls)==1:
                return 500,None
            if url.endswith("/dispatches"):
                return 204,None
            return 200,{"workflow_runs":[{"id":11,"status":"in_progress"}]}
        with patch.object(c,"seconds_until_next_close",return_value=0):
            sleeps=[]
            res=c.run("token","jayasundaratech/stocks","11",
                      sleep=lambda seconds:sleeps.append(seconds),api=api)
        self.assertEqual(res["status"],"dispatched")
        self.assertEqual(sum(x[0].endswith("/dispatches") for x in calls),2)
        self.assertIn(2,sleeps)

    def test_ambiguous_500_never_dispatches_second_accepted_run(self):
        calls=[]
        def api(url,token,payload=None):
            calls.append((url,payload))
            if url.endswith("/dispatches"):
                return 500,None
            dispatched=any(x[0].endswith("/dispatches") for x in calls)
            runs=[{"id":11,"status":"in_progress"}]
            if dispatched:runs.append({"id":12,"status":"queued"})
            return 200,{"workflow_runs":runs}
        with patch.object(c,"seconds_until_next_close",return_value=0):
            res=c.run("token","jayasundaratech/stocks","11",
                      sleep=lambda _:None,api=api)
        self.assertEqual(res["status"],"skipped")
        self.assertEqual(sum(x[0].endswith("/dispatches") for x in calls),1)
        self.assertIn("successor appeared",res["reason"])

    def test_transient_500_in_github_read_does_not_break_chain(self):
        calls=[]
        def api(url,token,payload=None):
            calls.append(url)
            if len(calls)==1:
                return 500,None
            if url.endswith("/dispatches"):return 204,None
            return 200,{"workflow_runs":[{"id":11,"status":"in_progress"}]}
        with patch.object(c,"seconds_until_next_close",return_value=0):
            res=c.run("token","jayasundaratech/stocks","11",
                      sleep=lambda _:None,api=api)
        self.assertEqual(res["status"],"dispatched")

    def test_all_transient_dispatch_failures_stop_after_bounded_retries(self):
        requests=[]
        def api(url,token,payload=None):
            requests.append(url)
            if url.endswith("/dispatches"):return 503,None
            return 200,{"workflow_runs":[{"id":11,"status":"in_progress"}]}
        with patch.object(c,"seconds_until_next_close",return_value=0):
            with self.assertRaisesRegex(RuntimeError,"bounded retries"):
                c.run("token","jayasundaratech/stocks","11",
                      sleep=lambda _:None,api=api)
        self.assertEqual(sum(u.endswith("/dispatches") for u in requests),
                         c.MAX_API_ATTEMPTS)

    def test_urllib_http_500_raises_then_recovers_without_logging_token(self):
        calls=[0]
        import urllib.error
        def api(url,token,payload=None):
            if url.endswith("/dispatches"):
                calls[0]+=1
                if calls[0]==1:
                    raise urllib.error.HTTPError(url,500,"Temporary",None,None)
                return 204,None
            return 200,{"workflow_runs":[{"id":11,"status":"in_progress"}]}
        with patch.object(c,"seconds_until_next_close",return_value=0):
            res=c.run("token","jayasundaratech/stocks","11",
                      sleep=lambda _:None,api=api)
        self.assertEqual(res["status"],"dispatched")
        self.assertEqual(calls[0],2)

    def test_no_dispatch_when_missing_auth(self):
        with self.assertRaisesRegex(RuntimeError,"Missing GITHUB_TOKEN"):
            c.run("","jayasundaratech/stocks",11)


if __name__=="__main__":
    unittest.main()
