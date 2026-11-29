import { useState, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import api, { getErrorMessage } from '../lib/api'
import AvatarEditor, { DEFAULT_AVATAR } from '../components/AvatarEditor'
import { AvatarConfig } from '../types'

function FileDrop({
  label,
  accept,
  required,
  onChange,
  hint,
}: {
  label: string
  accept: string
  required: boolean
  onChange: (f: File | null) => void
  hint: string
}) {
  const ref = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [drag, setDrag] = useState(false)

  function pick(files: FileList | null) {
    const f = files?.[0] ?? null
    setFile(f)
    onChange(f)
  }

  return (
    <div style={{ marginBottom: '28px' }}>
      <label className="label">{label}{required ? '' : ' (optional)'}</label>
      <div
        onClick={() => ref.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files) }}
        style={{
          border: drag ? '5px solid #000' : '3px solid #000',
          background: drag ? '#f0f0f0' : '#fff',
          padding: '32px 24px',
          textAlign: 'center',
          cursor: 'pointer',
          transition: 'all 0.1s',
        }}
      >
        {file ? (
          <div>
            <div style={{ fontFamily: '"Space Mono"', fontSize: '14px', fontWeight: 700 }}>{file.name}</div>
            <div style={{ fontFamily: '"Work Sans"', fontSize: '12px', color: '#555', marginTop: '4px' }}>
              {(file.size / 1024 / 1024).toFixed(2)} MB
            </div>
          </div>
        ) : (
          <div>
            <div style={{ fontFamily: '"Work Sans"', fontSize: '16px', fontWeight: 600 }}>DROP FILE HERE</div>
            <div style={{ fontFamily: '"Work Sans"', fontSize: '12px', color: '#555', marginTop: '8px' }}>{hint}</div>
            <div style={{ fontFamily: '"Work Sans"', fontSize: '12px', color: '#0000FF', marginTop: '8px' }}>or click to browse</div>
          </div>
        )}
        <input ref={ref} type="file" accept={accept} style={{ display: 'none' }} onChange={(e) => pick(e.target.files)} />
      </div>
    </div>
  )
}

export default function NewProjectPage() {
  const navigate = useNavigate()
  const [title, setTitle] = useState('')
  const [desc, setDesc] = useState('')
  const [audioFile, setAudioFile] = useState<File | null>(null)
  const [docFile, setDocFile] = useState<File | null>(null)
  const [avatar, setAvatar] = useState<AvatarConfig>(DEFAULT_AVATAR)
  const [loading, setLoading] = useState(false)
  const [stage, setStage] = useState('')
  const [error, setError] = useState('')

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!audioFile) { setError('Please upload an audio recording.'); return }
    if (audioFile.size > 500 * 1024 * 1024) { setError('Audio must be smaller than 500 MB.'); return }
    if (docFile && docFile.size > 100 * 1024 * 1024) { setError('Document must be smaller than 100 MB.'); return }
    setError('')
    setLoading(true)
    let createdProjectId: string | null = null

    try {
      // 1. Create project record
      setStage('Creating project...')
      const { data: project } = await api.post('/projects', { title, description: desc || undefined, avatar_config: avatar })
      createdProjectId = project.id

      // 2. Upload audio
      setStage('Uploading audio...')
      const audioForm = new FormData()
      audioForm.append('file', audioFile)
      await api.post(`/files/projects/${project.id}/audio`, audioForm, {
        onUploadProgress: (p) => {
          const pct = p.total ? Math.round((p.loaded / p.total) * 100) : 0
          setStage(`Uploading audio... ${pct}%`)
        },
      })

      // 3. Upload document (optional)
      if (docFile) {
        setStage('Uploading document...')
        const docForm = new FormData()
        docForm.append('file', docFile)
        await api.post(`/files/projects/${project.id}/document`, docForm)
      }

      navigate(`/projects/${project.id}`)
    } catch (err) {
      // Don't leave an empty project behind when an upload fails.
      if (createdProjectId) {
        try { await api.delete(`/projects/${createdProjectId}`) } catch { /* best effort */ }
      }
      setError(getErrorMessage(err, 'Upload failed. Please check the file and try again.'))
    } finally {
      setLoading(false)
      setStage('')
    }
  }

  return (
    <div style={{ minHeight: '100vh', background: '#fff' }}>
      <nav style={{ borderBottom: '5px solid #000', padding: '20px 40px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span style={{ fontFamily: '"Archivo Black"', fontSize: '24px' }}>EDUMOTION AI</span>
        <button className="btn-secondary" style={{ padding: '6px 16px', fontSize: '12px' }} onClick={() => navigate('/')}>
          ← DASHBOARD
        </button>
      </nav>

      <div style={{ maxWidth: '640px', margin: '0 auto', padding: '48px 40px' }}>
        <h2 style={{ fontFamily: '"Archivo Black"', fontSize: '48px', marginBottom: '8px' }}>NEW LECTURE</h2>
        <p style={{ fontFamily: '"Work Sans"', fontSize: '16px', color: '#555', marginBottom: '40px', lineHeight: '1.6' }}>
          Upload your lecture recording. EduMotion AI will transcribe, analyse, and produce
          a continuously animated explainer video — using your original voice. Add your own
          character images on the project page before rendering.
        </p>

        <form onSubmit={handleSubmit}>
          <div style={{ marginBottom: '24px' }}>
            <label className="label">Lecture Title</label>
            <input
              className="input"
              required
              minLength={1}
              maxLength={500}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Introduction to Quantum Mechanics"
            />
          </div>

          <div style={{ marginBottom: '24px' }}>
            <label className="label">Description <span style={{ fontWeight: 400, fontSize: '12px' }}>(optional)</span></label>
            <textarea
              className="input"
              rows={3}
              style={{ resize: 'vertical' }}
              value={desc}
              onChange={(e) => setDesc(e.target.value)}
              placeholder="Brief description of the lecture topic..."
            />
          </div>

          <div className="card" style={{ marginBottom: '28px', borderWidth: '3px' }}>
            <h4 style={{ marginBottom: '8px', textTransform: 'uppercase', letterSpacing: '1px' }}>Customise Your Avatar</h4>
            <p style={{ fontFamily: '"Work Sans"', fontSize: '13px', color: '#555', marginBottom: '20px' }}>
              Colors, style and movement can be changed later on the project page before re-rendering.
            </p>
            <AvatarEditor value={avatar} onChange={setAvatar} />
          </div>

          <FileDrop
            label="LECTURE AUDIO RECORDING"
            required
            accept=".wav,.mp3,.m4a,.aac,.ogg,.flac"
            hint="WAV, MP3, M4A, AAC, OGG or FLAC · Max 10 minutes · Max 500 MB"
            onChange={setAudioFile}
          />

          <FileDrop
            label="SUPPORTING DOCUMENT"
            required={false}
            accept=".pdf,.pptx"
            hint="PDF or PPTX · Max 100 MB · Optional — improves AI analysis"
            onChange={setDocFile}
          />

          {error && (
            <div style={{ marginBottom: '20px', padding: '12px', border: '3px solid #FF0000', color: '#FF0000', fontFamily: '"Space Mono"', fontSize: '13px' }}>
              {error}
            </div>
          )}

          {stage && (
            <div style={{ marginBottom: '20px', padding: '12px', border: '3px solid #000', fontFamily: '"Space Mono"', fontSize: '13px', background: '#f0f0f0' }}>
              {stage}
            </div>
          )}

          <div style={{ display: 'flex', gap: '16px' }}>
            <button type="submit" className="btn-primary" style={{ flex: 1, fontSize: '16px', padding: '14px 24px' }} disabled={loading}>
              {loading ? 'UPLOADING...' : 'CREATE PROJECT'}
            </button>
            <button type="button" className="btn-secondary" style={{ padding: '14px 24px' }} onClick={() => navigate('/')} disabled={loading}>
              CANCEL
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
