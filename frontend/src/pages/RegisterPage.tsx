import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import api, { getErrorMessage } from '../lib/api'

export default function RegisterPage() {
  const navigate = useNavigate()
  const [form, setForm] = useState({ email: '', username: '', password: '', full_name: '' })
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const update = (field: string) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((f) => ({ ...f, [field]: e.target.value }))

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    if (form.password.length < 8) { setError('Password must be at least 8 characters.'); return }
    setLoading(true)
    try {
      await api.post('/auth/register', form)
      navigate('/login')
    } catch (err) {
      setError(getErrorMessage(err, 'Registration failed.'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex flex-col items-center justify-center bg-white px-4">
      <div className="mb-10 text-center">
        <h1 style={{ fontFamily: '"Archivo Black"', fontSize: '48px', lineHeight: '1.05' }}>EDUMOTION AI</h1>
        <p style={{ fontFamily: '"Work Sans"', fontSize: '14px', letterSpacing: '2px', marginTop: '8px', textTransform: 'uppercase' }}>
          Your Voice. Our Intelligence. Animated Learning.
        </p>
      </div>

      <form onSubmit={handleSubmit} style={{ width: '100%', maxWidth: '440px' }}>
        <div className="card-elevated" style={{ padding: '40px' }}>
          <h3 style={{ fontFamily: '"Archivo Black"', fontSize: '32px', marginBottom: '32px' }}>
            CREATE ACCOUNT
          </h3>

          {[
            { label: 'Full Name', field: 'full_name', type: 'text', placeholder: 'Dr. Jane Smith', required: false },
            { label: 'Email', field: 'email', type: 'email', placeholder: 'teacher@example.com', required: true },
            { label: 'Username', field: 'username', type: 'text', placeholder: 'drjanesmith', required: true },
            { label: 'Password', field: 'password', type: 'password', placeholder: '••••••••', required: true },
          ].map(({ label, field, type, placeholder, required }) => (
            <div key={field} style={{ marginBottom: '20px' }}>
              <label className="label">{label}{!required && <span style={{ fontWeight: 400, fontSize: '12px' }}> (optional)</span>}</label>
              <input
                className="input"
                type={type}
                required={required}
                placeholder={placeholder}
                value={(form as any)[field]}
                onChange={update(field)}
              />
            </div>
          ))}

          {error && (
            <div style={{ marginBottom: '20px', padding: '12px', border: '3px solid #FF0000', color: '#FF0000', fontFamily: '"Space Mono"', fontSize: '13px' }}>
              {error}
            </div>
          )}

          <button type="submit" className="btn-primary" style={{ width: '100%', fontSize: '16px', padding: '14px 24px' }} disabled={loading}>
            {loading ? 'CREATING...' : 'CREATE ACCOUNT'}
          </button>

          <p style={{ marginTop: '24px', fontFamily: '"Work Sans"', fontSize: '14px', textAlign: 'center' }}>
            Already have an account? <Link to="/login" style={{ color: '#0000FF' }}>Sign in</Link>
          </p>
        </div>
      </form>
    </div>
  )
}
