"""Test that paper trading account persistence never reports a false save."""
import importlib.util
import pathlib
import types
import unittest

spec=importlib.util.spec_from_file_location("persist",pathlib.Path(__file__).with_name("persist_state.py"))
p=importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class FakeGit:
    def __init__(self, push_failures=0, remote_sha="base-sha", divergence=False, clean=False):
        self.calls=[]
        self.push_failures=push_failures
        self.remote_sha=remote_sha
        self.divergence=divergence
        self.clean=clean

    def __call__(self,*args):
        self.calls.append(args)
        cmd=args[0]
        if cmd=="diff":
            return types.SimpleNamespace(returncode=0 if self.clean else 1,stdout="")
        if cmd=="rev-parse":
            return types.SimpleNamespace(returncode=0,stdout="new-sha\n")
        if cmd=="push":
            if self.push_failures:
                self.push_failures-=1
                return types.SimpleNamespace(returncode=1,stdout="")
            return types.SimpleNamespace(returncode=0,stdout="")
        if cmd=="ls-remote":
            return types.SimpleNamespace(returncode=0,stdout=self.remote_sha+"\trefs/heads/paper-state\n")
        if cmd=="merge-base":
            return types.SimpleNamespace(returncode=1 if self.divergence else 0,stdout="")
        return types.SimpleNamespace(returncode=0,stdout="")


class PaperStatePersistenceTests(unittest.TestCase):
    def test_transient_push_rejection_is_retried_without_force(self):
        fake=FakeGit(push_failures=1)
        waits=[]
        result=p.save_paper_branch(sleeper=waits.append,command=fake)
        self.assertEqual(result,"persisted")
        self.assertEqual(waits,[3])
        self.assertEqual(sum(args[0]=="push" for args in fake.calls),2)
        self.assertFalse(any("--force" in args for args in fake.calls))

    def test_failed_response_after_successful_remote_update(self):
        fake=FakeGit(push_failures=1,remote_sha="new-sha")
        result=p.save_paper_branch(sleeper=lambda _:None,command=fake)
        self.assertEqual(result,"persisted")
        self.assertEqual(sum(args[0]=="push" for args in fake.calls),1)

    def test_remote_divergence_never_overwrites_account(self):
        fake=FakeGit(push_failures=1,divergence=True)
        with self.assertRaisesRegex(RuntimeError,"concurrently"):
            p.save_paper_branch(sleeper=lambda _:None,command=fake)
        self.assertEqual(sum(args[0]=="push" for args in fake.calls),1)

    def test_persistent_rejection_fails_closed(self):
        fake=FakeGit(push_failures=3)
        with self.assertRaisesRegex(RuntimeError,"bounded retries"):
            p.save_paper_branch(sleeper=lambda _:None,command=fake)
        self.assertEqual(sum(args[0]=="push" for args in fake.calls),3)

    def test_no_new_snapshot_no_git_push(self):
        fake=FakeGit(clean=True)
        result=p.save_paper_branch(command=fake)
        self.assertEqual(result,"already_current")
        self.assertFalse(any(args[0] in ("commit","push") for args in fake.calls))


if __name__=="__main__":
    unittest.main()
