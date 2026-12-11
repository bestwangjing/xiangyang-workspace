import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from backend import db,worker,models
from test_workspace import client

def test_recovery_keeps_lock_until_explicit_termination(client):
    job=worker.enqueue('model_test',{})
    with db.connect() as c: c.execute("UPDATE jobs SET state='recovery_required' WHERE id=?",(job['id'],))
    assert client.post('/api/jobs/'+job['id']+'/retry').status_code==409
    assert client.post('/api/jobs/'+job['id']+'/resolve',json={'reason':'尚未核实'}).status_code==400
    assert client.post('/api/jobs/'+job['id']+'/resolve',json={'remote_terminated':True,'reason':'已检查远端任务终止'}).status_code==200
    with db.connect() as c:
        assert not models.busy(c)
        assert db.one(c,'SELECT state FROM jobs WHERE id=?',(job['id'],))['state']=='failed'


def test_completed_remote_turn_is_cached_and_job_continues_without_duplicate(client):
    worker.worker.stop()
    job=worker.enqueue('model_test',{})
    key='model-test-call'
    with db.connect() as c:
        c.execute("UPDATE jobs SET state='recovery_required' WHERE id=?",(job['id'],))
        c.execute('INSERT INTO job_model_calls VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (job['id'],key,'thread-1','turn-1',1,'recovery_required',None,'gpt-test','transport closed',None,db.now(),db.now()))
    with patch.object(models,'inspect_codex_call',return_value={'status':'completed','text':'OK','model':'gpt-test','error':''}):
        assert models.reconcile_recovery_job(job['id'])['status']=='completed'
    with db.connect() as c:
        assert db.one(c,'SELECT state FROM jobs WHERE id=?',(job['id'],))['state']=='queued'
        call=db.one(c,'SELECT * FROM job_model_calls WHERE job_id=? AND call_key=?',(job['id'],key))
        assert call['state']=='completed' and call['text']=='OK'
    # A retried local workflow consumes the durable result and never starts a new SDK turn.
    with patch('openai_codex.client.CodexClient',side_effect=AssertionError('must not start duplicate turn')):
        result=models.generate_codex({'model_id':'gpt-test'},'ignored',job['id'],recovery_key=key)
    assert result['text']=='OK' and result['recovered'] is True


def test_legacy_ephemeral_remote_job_stops_waiting_and_can_be_retried(client):
    worker.worker.stop()
    job=worker.enqueue('model_test',{})
    with db.connect() as c:
        c.execute("UPDATE jobs SET state='recovery_required',result=? WHERE id=?",
            (db.dump({'remote_thread_id':'old-thread','remote_turn_id':'old-turn'}),job['id']))
    result=models.reconcile_recovery_job(job['id'])
    assert result['status']=='missing'
    with db.connect() as c:
        saved=db.one(c,'SELECT state,error FROM jobs WHERE id=?',(job['id'],))
    assert saved['state']=='failed'
    assert '临时线程' in saved['error'] and '可安全重试' in saved['error']


def test_unfinished_remote_turn_remains_locked_and_gets_next_check(client):
    worker.worker.stop()
    job=worker.enqueue('model_test',{})
    with db.connect() as c:
        c.execute("UPDATE jobs SET state='recovery_required' WHERE id=?",(job['id'],))
        c.execute('INSERT INTO job_model_calls VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (job['id'],'call','thread','turn',1,'recovery_required',None,'gpt-test',None,None,db.now(),db.now()))
    with patch.object(models,'inspect_codex_call',return_value={'status':'running','text':'','error':''}):
        result=models.reconcile_recovery_job(job['id'])
    assert result['status']=='running' and result['next_retry_at']
    with db.connect() as c:
        saved=db.one(c,'SELECT state,next_retry_at FROM jobs WHERE id=?',(job['id'],))
    assert saved['state']=='recovery_required' and saved['next_retry_at']

def test_offline_restore_preserves_previous_database(client):
    worker.worker.stop()
    backup=db.ROOT/'backups'/'test.db'
    with db.connect() as c,sqlite3.connect(backup) as dest: c.backup(dest)
    with db.connect() as c: c.execute("UPDATE accounts SET nickname='after-backup'")
    env={**os.environ,'XIANGYANG_DATA_ROOT':str(db.ROOT)}
    result=subprocess.run([sys.executable,'scripts/restore-database.py',str(backup)],env=env,capture_output=True)
    assert result.returncode==0,result.stderr
    with db.connect() as c: assert db.one(c,'SELECT nickname FROM accounts')['nickname']!='after-backup'
    previous=list((db.ROOT/'backups').glob('before-restore-*.db'))
    assert len(previous)==1
    with sqlite3.connect(previous[0]) as c: assert c.execute('SELECT nickname FROM accounts').fetchone()[0]=='after-backup'

def test_review_rules_frozen_with_task(client):
    before=client.get('/api/profile').json()
    assert before['review_rules']['min_sample']==5
    response=client.put('/api/rules/review',json={'expected_version':1,'payload':{**before['review_rules'],'min_sample':9}})
    assert response.status_code==200
    job=worker.enqueue('model_test',{})
    with db.connect() as c:
        payload=db.load(db.one(c,'SELECT payload FROM jobs WHERE id=?',(job['id'],))['payload'])
        assert payload['snapshot']['review_rules']['min_sample']==9
        c.execute("UPDATE jobs SET state='failed' WHERE id=?",(job['id'],))
