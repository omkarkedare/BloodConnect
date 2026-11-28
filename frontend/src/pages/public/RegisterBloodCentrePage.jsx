import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import authService from '../../services/authService';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Alert from '../../components/ui/Alert';
import { validateName } from '../../utils/validators';

export default function RegisterBloodCentrePage() {
  const navigate = useNavigate();
  const [form, setForm] = useState({
    full_name: '',
    email: '',
    password: '',
    phone: '',
    centre_name: '',
    licence_number: '',
    licence_authority: '',
    licence_expiry_date: '',
    address: '',
    city: '',
    state: '',
  });
  const [fieldErrors, setFieldErrors] = useState({});
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const todayIso = new Date().toISOString().split('T')[0];

  const handleChange = (field) => (e) => {
    setForm((prev) => ({ ...prev, [field]: e.target.value }));
    if (fieldErrors[field]) {
      setFieldErrors((prev) => ({ ...prev, [field]: '' }));
    }
  };

  const validateForm = () => {
    const errs = {};
    const nameErr = validateName(form.full_name, 'Representative full name');
    if (nameErr) errs.full_name = nameErr;

    const emailTrim = form.email.trim();
    if (!emailTrim || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(emailTrim)) {
      errs.email = 'Valid official email address is required.';
    }
    if (!form.password.trim() || form.password.trim().length < 6 || form.password.length > 72) {
      errs.password = 'Password must be 6 to 72 characters (cannot be blank).';
    }
    const phoneDigits = form.phone.replace(/\D/g, '');
    if (!form.phone.trim() || phoneDigits.length < 7 || phoneDigits.length > 15) {
      errs.phone = 'Valid contact phone (7 to 15 digits) is required.';
    }
    if (form.centre_name.trim().length < 3) {
      errs.centre_name = 'Blood centre name must be at least 3 characters.';
    }
    if (form.licence_number.trim().length < 3 || !/[a-zA-Z0-9]/.test(form.licence_number)) {
      errs.licence_number = 'Valid blood bank licence number is required.';
    }
    if (form.licence_authority.trim().length < 2) {
      errs.licence_authority = 'Licensing authority is required.';
    }
    if (!form.licence_expiry_date) {
      errs.licence_expiry_date = 'Licence expiry date is required.';
    } else if (form.licence_expiry_date < todayIso) {
      errs.licence_expiry_date = 'Licence expiry date cannot be in the past.';
    }
    if (form.city.trim().length < 2) {
      errs.city = 'City is required (at least 2 characters).';
    }
    if (form.state.trim().length < 2) {
      errs.state = 'State is required (at least 2 characters).';
    }
    if (form.address.trim().length < 5) {
      errs.address = 'Full street address is required (at least 5 characters).';
    }
    return errs;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    const errs = validateForm();
    if (Object.keys(errs).length > 0) {
      setFieldErrors(errs);
      setError('Please fix the highlighted registration fields below.');
      return;
    }

    setLoading(true);
    try {
      await authService.registerBloodCentre({
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        password: form.password,
        phone: form.phone.trim(),
        centre_name: form.centre_name.trim(),
        licence_number: form.licence_number.trim(),
        licence_authority: form.licence_authority.trim(),
        licence_expiry_date: form.licence_expiry_date,
        address: form.address.trim(),
        city: form.city.trim(),
        state: form.state.trim(),
      });
      navigate('/login');
    } catch (err) {
      const detail = err.response?.data?.detail;
      if (Array.isArray(detail)) {
        const mapped = {};
        const msgs = [];
        detail.forEach((d) => {
          const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : null;
          const msg = d.msg || 'Invalid value';
          if (field && typeof field === 'string') mapped[field] = msg;
          msgs.push(field ? `${field.replace('_', ' ')}: ${msg}` : msg);
        });
        setFieldErrors((prev) => ({ ...prev, ...mapped }));
        setError(msgs.join(' • '));
      } else {
        setError(typeof detail === 'string' ? detail : 'Blood centre registration failed.');
      }
    } finally {
      setLoading(false);
    }
  };

  const renderField = (name, label, { type = 'text', placeholder = '', span2 = false, min } = {}) => (
    <div className={span2 ? 'sm:col-span-2' : ''}>
      <label htmlFor={`bc-${name}`} className="block text-xs font-semibold text-surface-700 mb-1">
        {label} <span className="text-red-600">*</span>
      </label>
      <input
        id={`bc-${name}`}
        name={name}
        type={type}
        min={min}
        placeholder={placeholder}
        value={form[name]}
        onChange={handleChange(name)}
        aria-invalid={Boolean(fieldErrors[name])}
        className={`w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 ${
          fieldErrors[name]
            ? 'border-red-400 focus:ring-red-200 bg-red-50/30'
            : 'border-surface-300 focus:ring-primary-500'
        }`}
        required
      />
      {fieldErrors[name] && (
        <p className="text-xs text-red-600 mt-1">{fieldErrors[name]}</p>
      )}
    </div>
  );

  return (
    <div className="min-h-screen bg-surface-50 flex items-center justify-center p-4">
      <Card className="max-w-2xl w-full p-6 sm:p-8 space-y-5">
        <div>
          <h1 className="text-2xl font-bold text-surface-900">Register Licensed Blood Centre</h1>
          <p className="text-sm text-surface-500 mt-1">
            All fields marked with <span className="text-red-600 font-semibold">*</span> are mandatory.
            New centres start in pending approval until an administrator verifies your blood bank licence.
          </p>
        </div>
        {error && <Alert type="error" message={error} />}
        <form onSubmit={handleSubmit} noValidate className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {renderField('full_name', 'Representative Full Name', { placeholder: 'e.g., Dr. Ananya Kulkarni' })}
          {renderField('email', 'Official Email', { type: 'email', placeholder: 'director@bloodcentre.org' })}
          {renderField('password', 'Password', { type: 'password', placeholder: 'Minimum 6 characters' })}
          {renderField('phone', 'Contact Phone', { placeholder: 'e.g., 9876543210' })}
          {renderField('centre_name', 'Blood Centre Name', { placeholder: 'e.g., Pune Regional Blood Centre', span2: true })}
          {renderField('licence_number', 'Licence Number', { placeholder: 'e.g., SBTC-MH-2026-001' })}
          {renderField('licence_authority', 'Licensing Authority', { placeholder: 'e.g., SBTC Maharashtra' })}
          {renderField('licence_expiry_date', 'Licence Expiry Date', { type: 'date', min: todayIso })}
          {renderField('city', 'City', { placeholder: 'e.g., Pune' })}
          {renderField('state', 'State', { placeholder: 'e.g., Maharashtra' })}
          {renderField('address', 'Full Street Address', { placeholder: '123 Medical College Road, Shivajinagar', span2: true })}
          <div className="sm:col-span-2 flex items-center justify-between pt-2">
            <Link to="/login" className="text-sm text-primary-600 hover:underline">Back to Sign In</Link>
            <Button type="submit" isLoading={loading}>Submit Centre Application</Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
