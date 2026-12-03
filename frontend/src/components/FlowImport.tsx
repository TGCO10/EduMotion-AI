import { useCallback, useEffect, useState } from 'react'
import api, { getErrorMessage } from '../lib/api'
import { BrollClip, FlowBrollShot, FlowPrompts } from '../types'

function copyText(text: string) {
  if (navigator.clipboard?.writeText) {
    navigator.clipboard.writeText(text).catch(() => undefined)
    return
  }
  const area = document.createElement('textarea')
  area.value = text
  document.body.appendChild(area)
  area.select()
  document.execCommand('copy')
  document.body.removeChild(area)
}

function BrollRow({
  projectId,
  clip,
  busy,
  onChanged,
}: {
  projectId: string
  clip: BrollClip
  busy: boolean
  onChanged: () => Promise<void>
}) {
  const [start, setStart] = useState(String(clip.start_time))
  const [duration, setDuration] = useState(String(clip.duration))
  const [purpose, setPurpose] = useState(clip.purpose)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    setStart(String(clip.start_time))
    setDuration(String(clip.duration))
    setPurpose(clip.purpose)
  }, [clip.start_time, clip.duration, clip.purpose])

  async function save() {
    setSaving(true)
    try {
      await api.patch(`/files/projects/${projectId}/broll/${clip.id}`, {
        start_time: Math.max(0, Number(start) || 0),
        duration: Math.max(0.5, Math.min(30, Number(duration) || 4)),
        purpose,
      })
      await onChanged()
    } finally {
      setSaving(false)
    }
  }

  async function remove() {
    if (!window.confirm(`Remove B-roll clip "${clip.label}"?`)) return
    setSaving(true)
    try {
      await api.delete(`/files/projects/${projectId}/broll/${clip.id}`)
      await onChanged()
    } finally {
      setSaving(false)
    }
  }

  return (
    <div style={{ border: '2px solid #000', padding: '10px 12px', display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'flex-end' }}>
      <div style={{ flex: 1, minWidth: '170px' }}>
        <div style={{ fontFamily: '"Work Sans"', fontSize: '13px', fontWeight: 600 }}>{clip.label}</div>
        <div style={{ fontFamily: '"Space Mono"', fontSize: '10px', color: '#555' }}>
          {(clip.width || '?')}×{clip.height || '?'} · {clip.filename}
        </div>
      </div>
      <div style={{ width: '82px' }}>
        <label className="label" style={{ fontSize: '9px' }}>START (S)</label>
        <input className="input" type="number" min={0} step={0.1} value={start} onChange={(e) => setStart(e.target.value)} style={{ padding: '5px 6px', fontSize: '11px' }} />
      </div>
      <div style={{ width: '82px' }}>
        <label className="label" style={{ fontSize: '9px' }}>LENGTH (S)</label>
        <input className="input" type="number" min={0.5} max={30} step={0.1} value={duration} onChange={(e) => setDuration(e.target.value)} style={{ padding: '5px 6px', fontSize: '11px' }} />
      </div>
      <div style={{ width: '120px' }}>
        <label className="label" style={{ fontSize: '9px' }}>PURPOSE</label>
        <select className="input" value={purpose} onChange={(e) => setPurpose(e.target.value)} style={{ padding: '5px 6px', fontSize: '11px' }}>
          <option value="intro">Intro</option>
          <option value="transition">Transition</option>
          <option value="concept">Concept</option>
        </select>
      </div>
      <button className="btn-secondary" style={{ padding: '5px 9px', fontSize: '10px' }} onClick={save} disabled={saving || busy}>
        SAVE
      </button>
      <button className="btn-destructive" style={{ padding: '5px 9px', fontSize: '10px' }} onClick={remove} disabled={saving || busy}>
        X
      </button>
    </div>
  )
}

export default function FlowImport({
  projectId,
  onChanged,
}: {
  projectId: string
  onChanged: () => Promise<void> | void
}) {
  const [prompts, setPrompts] = useState<FlowPrompts | null>(null)
  const [clips, setClips] = useState<BrollClip[]>([])
  const [file, setFile] = useState<File | null>(null)
  const [label, setLabel] = useState('')
  const [purpose, setPurpose] = useState('concept')
  const [startTime, setStartTime] = useState('0')
  const [duration, setDuration] = useState('4')
  const [selectedShot, setSelectedShot] = useState<FlowBrollShot | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const fetchAll = useCallback(async () => {
    try {
      const [promptRes, clipRes] = await Promise.all([
        api.get(`/projects/${projectId}/flow/prompts`),
        api.get(`/files/projects/${projectId}/broll`),
      ])
      setPrompts(promptRes.data)
      setClips(clipRes.data)
    } catch (err) {
      setError(getErrorMessage(err, 'Could not load the Flow workflow.'))
    }
  }, [projectId])

  useEffect(() => {
    fetchAll()
  }, [fetchAll])

  function useSlot(shot: FlowBrollShot) {
    setSelectedShot(shot)
    setStartTime(String(shot.start_time))
    setDuration(String(Math.min(30, Math.max(0.5, shot.duration))))
    setLabel(shot.title)
    setPurpose(shot.shot_id === 'broll_intro' ? 'intro' : 'concept')
    setNotice(`Selected slot: ${shot.title}`)
  }

  async function upload() {
    if (!file) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('label', label || file.name.replace(/\.[^.]+$/, ''))
      form.append('purpose', purpose)
      form.append('start_time', String(Math.max(0, Number(startTime) || 0)))
      form.append('duration', String(Math.max(0.5, Math.min(30, Number(duration) || 4))))
      await api.post(`/files/projects/${projectId}/broll`, form)
      setFile(null)
      setLabel('')
      setSelectedShot(null)
      setNotice('B-roll imported. Re-render the project to composite it.')
      await fetchAll()
      await onChanged()
    } catch (err) {
      setError(getErrorMessage(err, 'Could not import the B-roll clip.'))
    } finally {
      setBusy(false)
    }
  }

  async function refreshClips() {
    const { data } = await api.get(`/files/projects/${projectId}/broll`)
    setClips(data)
    await onChanged()
  }

  return (
    <div>
      <p style={{ fontFamily: '"Work Sans"', fontSize: '13px', color: '#555', lineHeight: '1.6', marginBottom: '16px' }}>
        Google Flow is a consumer studio, so this workflow is semi-automatic. Copy each prompt into Flow,
        render the character poses and short B-roll shots, then import the exports here. The app handles
        rigging, lip-sync, citation visuals and final compositing locally.
      </p>

      {error && (
        <div style={{ padding: '10px', border: '2px solid #FF0000', color: '#FF0000', fontFamily: '"Space Mono"', fontSize: '12px', marginBottom: '14px' }}>
          {error}
        </div>
      )}
      {notice && (
        <div style={{ padding: '10px', border: '2px solid #008000', color: '#008000', fontFamily: '"Space Mono"', fontSize: '12px', marginBottom: '14px' }}>
          {notice}
        </div>
      )}

      {prompts && (
        <>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: '16px', alignItems: 'center', marginBottom: '10px' }}>
            <div style={{ fontFamily: '"Space Mono"', fontSize: '12px', fontWeight: 700 }}>
              ART DIRECTION: {prompts.art_style.toUpperCase()} · {prompts.broll_shots.length} B-ROLL SLOTS
            </div>
            <button
              className="btn-secondary"
              style={{ padding: '5px 10px', fontSize: '10px' }}
              onClick={() => copyText(prompts.instructions.join('\n'))}
            >
              COPY WORKFLOW
            </button>
          </div>

          <details style={{ border: '2px solid #000', padding: '10px 12px', marginBottom: '14px' }}>
            <summary style={{ cursor: 'pointer', fontFamily: '"Space Mono"', fontSize: '12px', fontWeight: 700 }}>
              STEP 1 — CHARACTER POSE PROMPTS ({prompts.character_prompts.length})
            </summary>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '10px', maxHeight: '330px', overflowY: 'auto' }}>
              {prompts.character_prompts.map((item) => (
                <div key={item.pose} style={{ borderLeft: '5px solid #000', padding: '6px 10px', background: '#fafafa' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', alignItems: 'center' }}>
                    <strong style={{ fontFamily: '"Space Mono"', fontSize: '11px' }}>{item.pose.toUpperCase()}</strong>
                    <button className="btn-secondary" style={{ padding: '3px 7px', fontSize: '9px' }} onClick={() => copyText(item.prompt)}>
                      COPY
                    </button>
                  </div>
                  <div style={{ fontFamily: '"Work Sans"', fontSize: '12px', lineHeight: '1.5', marginTop: '4px' }}>{item.prompt}</div>
                </div>
              ))}
            </div>
          </details>

          <details style={{ border: '2px solid #000', padding: '10px 12px', marginBottom: '16px' }}>
            <summary style={{ cursor: 'pointer', fontFamily: '"Space Mono"', fontSize: '12px', fontWeight: 700 }}>
              STEP 2 — DECORATIVE B-ROLL SHOT LIST
            </summary>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '10px' }}>
              {prompts.broll_shots.map((shot) => (
                <div key={shot.shot_id} style={{ border: '2px solid #ddd', padding: '8px 10px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
                    <strong style={{ fontFamily: '"Space Mono"', fontSize: '11px' }}>
                      {shot.start_time.toFixed(1)}s · {shot.duration.toFixed(1)}s · {shot.title}
                    </strong>
                    <div style={{ display: 'flex', gap: '6px' }}>
                      <button className="btn-secondary" style={{ padding: '3px 7px', fontSize: '9px' }} onClick={() => copyText(shot.prompt)}>
                        COPY PROMPT
                      </button>
                      <button className="btn-primary" style={{ padding: '3px 7px', fontSize: '9px' }} onClick={() => useSlot(shot)}>
                        USE SLOT
                      </button>
                    </div>
                  </div>
                  <div style={{ fontFamily: '"Work Sans"', fontSize: '12px', color: '#555', lineHeight: '1.5', marginTop: '4px' }}>{shot.reason}</div>
                </div>
              ))}
            </div>
          </details>
        </>
      )}

      <div style={{ border: '2px solid #000', padding: '12px', marginBottom: '16px' }}>
        <div style={{ fontFamily: '"Space Mono"', fontSize: '12px', fontWeight: 700, marginBottom: '10px' }}>
          STEP 3 — IMPORT FLOW EXPORTS
        </div>
        {selectedShot && (
          <div style={{ fontFamily: '"Work Sans"', fontSize: '12px', color: '#555', marginBottom: '10px' }}>
            Filling slot: <strong>{selectedShot.title}</strong> at {selectedShot.start_time.toFixed(1)}s
          </div>
        )}
        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div style={{ flex: 1, minWidth: '210px' }}>
            <label className="label">VIDEO FILE</label>
            <input className="input" type="file" accept=".mp4,.mov,.webm,.m4v" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </div>
          <div style={{ minWidth: '160px' }}>
            <label className="label">LABEL</label>
            <input className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Concept shot" />
          </div>
          <div style={{ width: '105px' }}>
            <label className="label">START (S)</label>
            <input className="input" type="number" min={0} step={0.1} value={startTime} onChange={(e) => setStartTime(e.target.value)} />
          </div>
          <div style={{ width: '105px' }}>
            <label className="label">LENGTH (S)</label>
            <input className="input" type="number" min={0.5} max={30} step={0.1} value={duration} onChange={(e) => setDuration(e.target.value)} />
          </div>
          <div style={{ width: '130px' }}>
            <label className="label">PURPOSE</label>
            <select className="input" value={purpose} onChange={(e) => setPurpose(e.target.value)}>
              <option value="intro">Intro</option>
              <option value="transition">Transition</option>
              <option value="concept">Concept</option>
            </select>
          </div>
          <button className="btn-primary" style={{ padding: '10px 16px', fontSize: '11px' }} onClick={upload} disabled={busy || !file}>
            {busy ? 'IMPORTING...' : 'IMPORT CLIP'}
          </button>
        </div>
      </div>

      {clips.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <div style={{ fontFamily: '"Space Mono"', fontSize: '12px', fontWeight: 700 }}>IMPORTED B-ROLL ({clips.length})</div>
          {clips.map((clip) => (
            <BrollRow key={clip.id} projectId={projectId} clip={clip} busy={busy} onChanged={refreshClips} />
          ))}
        </div>
      )}
    </div>
  )
}
