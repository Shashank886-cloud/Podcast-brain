import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { type R } from '../api'
import { Card, Collapse, ErrorBox, H2, IdChip, Loading, Markdown, PageHeader, Tabs } from '../ui'
import { fmtBytes } from './Sources'

function Text({ text, mono = true }: { text?: string; mono?: boolean }) {
  if (text === undefined) return <p className="text-[13px] text-muted">Not shown here (binary or very large file).</p>
  return <pre className={`deva max-h-[560px] overflow-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-3 text-[12px] ${mono ? 'font-mono' : ''}`}>{text}</pre>
}

export default function TaskDetail() {
  const { ep = '', id = '' } = useParams()
  const q = useQuery({ queryKey: ['task', ep, id], queryFn: async () => { const r = await fetch(`/api/episodes/${ep}/tasks/${id}`); const d = await r.json(); if (!r.ok) throw new Error(d.detail); return d } })
  const [tab, setTab] = useState('replies')
  const d = q.data as R | undefined
  return (
    <div>
      <PageHeader eyebrow={<span><span className="font-mono">{ep}</span> › <Link to={`/ep/${ep}/run`} className="underline">Run</Link> › Task</span>}
        title={<span className="flex items-center gap-2">{id} {d && <span className="text-[16px] font-semibold text-muted">· {d.component}</span>}</span>}
        sub={d ? `Folder: ${d.folder}` : undefined} />
      {q.isLoading && <Loading />}
      {q.error && <ErrorBox error={q.error} what="this task" />}
      {d && (
        <>
          {d.run && (
            <Card className="mb-4 text-[13.5px]">
              <div><b>Run:</b> {d.run.status} · started {String(d.run.started_at).replace('T', ' ').slice(0, 16)}{d.run.model ? ` · model ${d.run.model}` : ''} · {d.run.usage?.calls ?? 0} calls to Claude</div>
              <div className="mt-1 text-muted">{d.run.message}</div>
            </Card>
          )}
          <Tabs value={tab} onChange={setTab} tabs={[
            { key: 'replies', label: `Replies (${d.replies.length})` }, { key: 'package', label: `Package sent (${d.package.length + (d.starter ? 1 : 0)})` },
            { key: 'files', label: `Reports and SYNC (${d.files.length})` }, { key: 'merge', label: 'What the merge changed' }]} />
          <div className="mt-4 space-y-3">
            {tab === 'replies' && (d.replies.length === 0 ? <p className="text-[13.5px] text-muted">No reply has come back yet.</p> : (d.replies as R[]).map((r) => (
              <Card key={r.name}>
                <div className="font-semibold">{r.name} {r.receipt && <span className="text-[12.5px] font-normal text-muted">· received {String(r.receipt.received_at).replace('T', ' ').slice(0, 16)} · {r.receipt.json_found ? 'JSON found' : 'no JSON block'}{r.receipt.stale ? ' · based on an older EID' : ''}</span>}</div>
                <div className="mt-2"><Collapse summary="Read the reply" defaultOpen={d.replies.length === 1}><Text text={r.text} mono={false} /></Collapse></div>
                {r.json && <div className="mt-2"><Collapse summary="The JSON block"><Text text={JSON.stringify(r.json, null, 1)} /></Collapse></div>}
                {r.receipt && <div className="mt-2"><Collapse summary="The receipt"><Text text={JSON.stringify(r.receipt, null, 1)} /></Collapse></div>}
              </Card>
            )))}
            {tab === 'package' && (
              <>
                {d.starter && <Card><div className="font-semibold">Task starter</div><div className="mt-2"><Collapse summary="Read it" defaultOpen><Text text={d.starter.text} mono={false} /></Collapse></div></Card>}
                {(d.package as R[]).map((f) => (
                  <Card key={f.path}><div className="flex justify-between"><span className="font-mono text-[12.5px]">{f.path}</span><span className="text-[12px] text-muted">{fmtBytes(f.bytes)}</span></div>
                    {f.text !== undefined ? <div className="mt-2"><Collapse summary="Show"><Text text={f.text} /></Collapse></div> : <p className="mt-1 text-[12.5px] text-muted">The dossier snapshot (or a binary file): see the Validation and Logs pages.</p>}</Card>
                ))}
              </>
            )}
            {tab === 'files' && (d.files.length === 0 ? <p className="text-[13.5px] text-muted">No proposal report or SYNC.md yet: they are written when the task is merged.</p> : (d.files as R[]).map((f) => (
              <Card key={f.path}><div className="font-mono text-[12.5px]">{f.name}</div>
                <div className="mt-2">{f.name.endsWith('.md') && f.text ? <Collapse summary="Read" defaultOpen={f.name === 'SYNC.md'}><Markdown>{f.text}</Markdown></Collapse> : <Collapse summary="Show"><Text text={f.text} /></Collapse>}</div></Card>
            )))}
            {tab === 'merge' && (d.merged.length === 0 ? <p className="text-[13.5px] text-muted">The activity log has no entries for this task yet.</p> : (
              <Card>
                <H2>Activity log entries for {id}</H2>
                {(d.merged as R[]).map((m) => (
                  <div key={m.action} className="mb-3">
                    <div className="font-semibold">{m.action} <span className="font-normal text-muted">({m.count})</span></div>
                    <ul className="mt-1 space-y-0.5 text-[12.5px]">{(m.entries as R[]).map((e) => <li key={e.activity_id}><IdChip id={e.activity_id} link={false} /> {e.object_id && <IdChip id={e.object_id} />} <span className="text-muted">{e.reason}</span></li>)}</ul>
                  </div>
                ))}
              </Card>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
