import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import api from '../lib/api'
import { useAuthStore } from '../store/authStore'
import { Project } from '../types'
import StatusChip from '../components/StatusChip'

function formatDuration(secs?: number) {
  if (!secs) return '—'
  const m = Math.floor(secs / 60)
  const s = Math.floor(secs % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })
}

export default function DashboardPage() {
  const navigate = useNavigate()
  const { user, logout } = useAuthStore()
  const [projects, setProjects] = useState<Project[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get('/projects')
      .then((r) => setProjects(r.data))
      .catch(() => setError('Failed to load projects.'))
      .finally(() => setLoading(false))
  }, [])

  function handleLogout() {
    logout()
    navigate('/login')
  }

  return (
    <div style={{ minHeight: '100vh', background: '#fff' }}>
      {/* Nav */}
      <nav style={{ borderBottom: '5px solid #000', padding: '20px 40px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span style={{ fontFamily: '"Archivo Black"', fontSize: '24px' }}>EDUMOTION AI</span>
        <div style={{ display: 'flex', gap: '24px', alignItems: 'center' }}>
          <span style={{ fontFamily: '"Work Sans"', fontSize: '14px' }}>
            {user?.full_name || user?.username}
          </span>
          <button className="btn-secondary" style={{ padding: '6px 16px', fontSize: '12px' }} onClick={handleLogout}>
            LOGOUT
          </button>
        </div>
      </nav>

      <div style={{ maxWidth: '1100px', margin: '0 auto', padding: '48px 40px' }}>
        {/* Header row */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '40px' }}>
          <div>
            <h2 style={{ fontFamily: '"Archivo Black"', fontSize: '48px', lineHeight: '1.05' }}>
              MY LECTURES
            </h2>
            <p style={{ fontFamily: '"Work Sans"', fontSize: '16px', marginTop: '8px', color: '#555' }}>
              {projects.length > 0 ? `${projects.length} project${projects.length !== 1 ? 's' : ''}` : 'No projects yet'}
            </p>
          </div>
          <button className="btn-primary" style={{ fontSize: '16px', padding: '14px 32px' }} onClick={() => navigate('/new')}>
            + NEW LECTURE
          </button>
        </div>

        {/* Error */}
        {error && (
          <div style={{ padding: '16px', border: '3px solid #FF0000', color: '#FF0000', marginBottom: '24px', fontFamily: '"Space Mono"', fontSize: '13px' }}>
            {error}
          </div>
        )}

        {/* Loading */}
        {loading && (
          <div style={{ padding: '64px', textAlign: 'center', border: '3px solid #000', fontFamily: '"Work Sans"', fontSize: '16px' }}>
            LOADING...
          </div>
        )}

        {/* Empty state */}
        {!loading && !error && projects.length === 0 && (
          <div style={{ padding: '80px 40px', border: '5px solid #000', textAlign: 'center' }}>
            <h3 style={{ fontFamily: '"Archivo Black"', fontSize: '32px', marginBottom: '16px' }}>
              NO LECTURES YET
            </h3>
            <p style={{ fontFamily: '"Work Sans"', fontSize: '16px', marginBottom: '32px', color: '#555', lineHeight: '1.6' }}>
              Upload your first lecture recording to get started.<br />
              EduMotion AI will transcribe, analyse, and animate it.
            </p>
            <button className="btn-primary" style={{ fontSize: '16px', padding: '14px 40px' }} onClick={() => navigate('/new')}>
              UPLOAD YOUR FIRST LECTURE
            </button>
          </div>
        )}

        {/* Project list */}
        {!loading && projects.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0' }}>
            {/* Table header */}
            <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr 1fr 1fr', gap: '0', borderTop: '5px solid #000', borderLeft: '3px solid #000', borderRight: '3px solid #000' }}>
              {['TITLE', 'STATUS', 'DURATION', 'CREATED', 'ACTIONS'].map((h) => (
                <div key={h} style={{ padding: '12px 16px', background: '#000', color: '#fff', fontFamily: '"Work Sans"', fontSize: '12px', letterSpacing: '2px', fontWeight: 600, borderRight: '1px solid #333' }}>
                  {h}
                </div>
              ))}
            </div>
            {projects.map((p, i) => (
              <div
                key={p.id}
                style={{
                  display: 'grid',
                  gridTemplateColumns: '2fr 1fr 1fr 1fr 1fr',
                  borderLeft: '3px solid #000',
                  borderRight: '3px solid #000',
                  borderBottom: i === projects.length - 1 ? '3px solid #000' : '1px solid #000',
                  background: i % 2 === 0 ? '#fff' : '#fafafa',
                }}
              >
                <div style={{ padding: '16px', borderRight: '1px solid #ccc', cursor: 'pointer', fontFamily: '"Work Sans"', fontSize: '15px', fontWeight: 600 }}
                  onClick={() => navigate(`/projects/${p.id}`)}>
                  {p.title}
                </div>
                <div style={{ padding: '16px', borderRight: '1px solid #ccc', display: 'flex', alignItems: 'center' }}>
                  <StatusChip status={p.status} />
                </div>
                <div style={{ padding: '16px', borderRight: '1px solid #ccc', fontFamily: '"Space Mono"', fontSize: '14px', display: 'flex', alignItems: 'center' }}>
                  {formatDuration(p.audio_duration_seconds)}
                </div>
                <div style={{ padding: '16px', borderRight: '1px solid #ccc', fontFamily: '"Work Sans"', fontSize: '14px', color: '#555', display: 'flex', alignItems: 'center' }}>
                  {formatDate(p.created_at)}
                </div>
                <div style={{ padding: '12px 16px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <button className="btn-secondary" style={{ padding: '4px 12px', fontSize: '11px' }} onClick={() => navigate(`/projects/${p.id}`)}>
                    OPEN
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
