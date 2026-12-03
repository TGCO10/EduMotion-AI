import { useEffect, useRef, useState } from 'react'
import api, { getErrorMessage } from '../lib/api'
import { CharacterImage, CharacterPose } from '../types'

const POSES: { value: CharacterPose; label: string }[] = [
  { value: 'default', label: 'Default' },
  { value: 'idle', label: 'Idle' },
  { value: 'explaining', label: 'Explaining' },
  { value: 'pointing', label: 'Pointing' },
  { value: 'thinking', label: 'Thinking' },
  { value: 'writing', label: 'Writing' },
  { value: 'happy', label: 'Happy' },
  { value: 'excited', label: 'Excited' },
  { value: 'concerned', label: 'Concerned' },
]

export default function CharacterManager({
  projectId,
  characters,
  onChanged,
  onSelectPrimary,
}: {
  projectId: string
  characters: CharacterImage[]
  onChanged: () => Promise<void> | void
  onSelectPrimary: (id: string) => void
}) {
  const [file, setFile] = useState<File | null>(null)
  const [label, setLabel] = useState('')
  const [role, setRole] = useState<'presenter' | 'supporting' | 'prop'>('presenter')
  const [pose, setPose] = useState<CharacterPose>('default')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [urls, setUrls] = useState<Record<string, string>>({})
  const urlsRef = useRef<Record<string, string>>({})

  useEffect(() => {
    urlsRef.current = urls
  }, [urls])

  useEffect(() => {
    let active = true
    characters.forEach((character) => {
      if (urlsRef.current[character.id]) return
      api.get(`/files/projects/${projectId}/characters/${character.id}/image`, { responseType: 'blob' })
        .then((res) => {
          if (!active) return
          const url = URL.createObjectURL(new Blob([res.data], { type: res.data.type || 'image/png' }))
          setUrls((prev) => ({ ...prev, [character.id]: url }))
        })
        .catch(() => undefined)
    })
    return () => { active = false }
  }, [characters, projectId])

  useEffect(() => () => {
    Object.values(urlsRef.current).forEach((url) => URL.revokeObjectURL(url))
  }, [])

  async function upload() {
    if (!file) return
    setBusy(true)
    setError('')
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('label', label || file.name.replace(/\.[^.]+$/, ''))
      form.append('role', role)
      form.append('pose', pose)
      const { data } = await api.post(`/files/projects/${projectId}/characters`, form)
      setFile(null)
      setLabel('')
      setPose('default')
      if (data.is_primary) onSelectPrimary(data.id)
      await onChanged()
    } catch (err) {
      setError(getErrorMessage(err, 'Could not upload character image.'))
    } finally {
      setBusy(false)
    }
  }

  async function useAsPresenter(character: CharacterImage) {
    setBusy(true)
    setError('')
    try {
      await api.patch(`/files/projects/${projectId}/characters/${character.id}`, { is_primary: true, role: 'presenter' })
      onSelectPrimary(character.id)
      await onChanged()
    } catch (err) {
      setError(getErrorMessage(err, 'Could not select character.'))
    } finally {
      setBusy(false)
    }
  }

  async function changePose(character: CharacterImage, nextPose: CharacterPose) {
    setBusy(true)
    setError('')
    try {
      await api.patch(`/files/projects/${projectId}/characters/${character.id}`, { pose: nextPose })
      await onChanged()
    } catch (err) {
      setError(getErrorMessage(err, 'Could not update pose.'))
    } finally {
      setBusy(false)
    }
  }

  async function remove(character: CharacterImage) {
    if (!window.confirm(`Remove ${character.label}?`)) return
    setBusy(true)
    setError('')
    try {
      await api.delete(`/files/projects/${projectId}/characters/${character.id}`)
      const url = urlsRef.current[character.id]
      if (url) URL.revokeObjectURL(url)
      setUrls((prev) => {
        const next = { ...prev }
        delete next[character.id]
        return next
      })
      await onChanged()
    } catch (err) {
      setError(getErrorMessage(err, 'Could not remove character.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <p style={{ fontFamily: '"Work Sans"', fontSize: '13px', color: '#555', lineHeight: '1.6', marginBottom: '16px' }}>
        Upload PNG, JPG or WEBP images of your characters. Upload one image per pose so the
        presenter can point, write, think and react as the lesson changes. Use <strong>Save &amp;
        Re-Render</strong> after changing images.
      </p>

      {error && (
        <div style={{ padding: '10px', border: '2px solid #FF0000', color: '#FF0000', fontFamily: '"Space Mono"', fontSize: '12px', marginBottom: '14px' }}>
          {error}
        </div>
      )}

      <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: '18px' }}>
        <div style={{ flex: 1, minWidth: '180px' }}>
          <label className="label">IMAGE FILE</label>
          <input className="input" type="file" accept=".png,.jpg,.jpeg,.webp" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </div>
        <div style={{ minWidth: '150px' }}>
          <label className="label">NAME</label>
          <input className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. Prof. Ada" />
        </div>
        <div style={{ minWidth: '140px' }}>
          <label className="label">ROLE</label>
          <select className="input" value={role} onChange={(e) => setRole(e.target.value as typeof role)}>
            <option value="presenter">Presenter</option>
            <option value="supporting">Supporting</option>
            <option value="prop">Prop / cameo</option>
          </select>
        </div>
        <div style={{ minWidth: '140px' }}>
          <label className="label">POSE</label>
          <select className="input" value={pose} onChange={(e) => setPose(e.target.value as CharacterPose)}>
            {POSES.map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
        </div>
        <button className="btn-primary" style={{ padding: '10px 18px', fontSize: '12px' }} onClick={upload} disabled={busy || !file}>
          {busy ? 'WORKING...' : 'ADD CHARACTER'}
        </button>
      </div>

      {characters.length === 0 ? (
        <div style={{ padding: '18px', border: '2px dashed #999', fontFamily: '"Work Sans"', fontSize: '13px', color: '#666' }}>
          No character images yet. If you do not upload one, the drawn presenter is used.
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: '14px' }}>
          {characters.map((character) => (
            <div key={character.id} style={{ border: `3px solid ${character.is_primary ? '#008000' : '#000'}`, padding: '8px' }}>
              <div style={{ height: '150px', background: '#f2f2f2', overflow: 'hidden', marginBottom: '8px' }}>
                {urls[character.id] ? (
                  <img src={urls[character.id]} alt={character.label} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
                ) : (
                  <div style={{ padding: '20px', fontFamily: '"Space Mono"', fontSize: '11px', color: '#777' }}>LOADING...</div>
                )}
              </div>
              <div style={{ fontFamily: '"Work Sans"', fontSize: '13px', fontWeight: 600, overflowWrap: 'anywhere' }}>{character.label}</div>
              <div style={{ fontFamily: '"Space Mono"', fontSize: '11px', color: '#555', marginBottom: '6px' }}>
                {character.role} {character.is_primary ? '· MAIN' : ''}
              </div>
              <select
                className="input"
                value={character.pose || 'default'}
                onChange={(e) => changePose(character, e.target.value as CharacterPose)}
                disabled={busy}
                style={{ padding: '5px 6px', fontSize: '11px', marginBottom: '8px' }}
                title="Pose tag used to pick this sprite during the matching beat"
              >
                {POSES.map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </select>
              <div style={{ display: 'flex', gap: '6px' }}>
                {!character.is_primary && (
                  <button className="btn-secondary" style={{ padding: '5px 8px', fontSize: '10px', flex: 1 }} onClick={() => useAsPresenter(character)} disabled={busy}>
                    USE AS PRESENTER
                  </button>
                )}
                <button className="btn-destructive" style={{ padding: '5px 8px', fontSize: '10px' }} onClick={() => remove(character)} disabled={busy}>
                  DELETE
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
