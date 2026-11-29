import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import api, { getErrorMessage } from '../lib/api'
import { useAuthStore } from '../store/authStore'

export default function LoginPage() {
  const navigate = useNavigate()
  const { setToken, setUser } = useAuthStore()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const { data } = await api.post('/auth/login', { email, password })
      setToken(data.access_token)
      const me = await api.get('/auth/me')
      setUser(me.data)
      navigate('/')
    } catch (err) {
      setError(getErrorMessage(err, 'Login failed. Check your credentials.'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex flex-col items-center justify-center bg-white px-4">
      {/* Header */}
      <div className="mb-10 text-center">
        <h1 style={{ fontFamily: '"Archivo Black", sans-serif', fontSize: '48px', lineHeight: '1.05' }}>
          EDUMOTION AI
        </h1>
        <p style={{ fontFamily: '"Work Sans", sans-serif', fontSize: '14px', letterSpacing: '2px', marginTop: '8px', textTransform: 'uppercase' }}>
          Your Voice. Our Intelligence. Animated Learning.
        </p>
        <p style={{ fontFamily: 'Work Sans', fontSize: '12px', marginTop: '4px', color: '#555' }}>
          GLA University — Group G333
        </p>
      </div>

      {/* Form */}
      <form onSubmit={handleSubmit} style={{ width: '100%', maxWidth: '440px' }}>
        <div className="card-elevated" style={{ padding: '40px' }}>
          <h3 style={{ fontFamily: '"Archivo Black"', fontSize: '32px', marginBottom: '32px' }}>
            SIGN IN
          </h3>

          <div style={{ marginBottom: '20px' }}>
            <label className="label">Email</label>
            <input
              className={`input ${error ? 'error' : ''}`}
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="teacher@example.com"
            />
          </div>

          <div style={{ marginBottom: '28px' }}>
            <label className="label">Password</label>
            <input
              className={`input ${error ? 'error' : ''}`}
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
            />
          </div>

          {error && (
            <div style={{ marginBottom: '20px', padding: '12px', border: '3px solid #FF0000', color: '#FF0000', fontFamily: '"Space Mono"', fontSize: '13px' }}>
              {error}
            </div>
          )}

          <button
            type="submit"
            className="btn-primary"
            style={{ width: '100%', fontSize: '16px', padding: '14px 24px' }}
            disabled={loading}
          >
            {loading ? 'SIGNING IN...' : 'SIGN IN'}
          </button>

          <p style={{ marginTop: '24px', fontFamily: '"Work Sans"', fontSize: '14px', textAlign: 'center' }}>
            No account?{' '}
            <Link to="/register" style={{ color: '#0000FF' }}>Create one</Link>
          </p>
        </div>
      </form>
    </div>
  )
}
