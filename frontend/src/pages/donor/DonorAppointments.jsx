import { useEffect, useState } from 'react';
import bloodCentreService from '../../services/bloodCentreService';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import Alert from '../../components/ui/Alert';

export default function DonorAppointments() {
  const [centres, setCentres] = useState([]);
  const [appeals, setAppeals] = useState([]);
  const [appointments, setAppointments] = useState([]);
  const [form, setForm] = useState({ centre_id: '', scheduled_at: '', notes: '' });
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const load = async () => {
    try {
      const [cRes, aRes, apRes] = await Promise.all([
        bloodCentreService.getApprovedCentres(),
        bloodCentreService.getOpenAppeals(),
        bloodCentreService.getMyAppointments(),
      ]);
      setCentres(cRes.data);
      setAppeals(aRes.data);
      setAppointments(apRes.data);
    } catch (e) {
      setErr(e.response?.data?.detail || 'Failed to load appointments.');
    }
  };

  useEffect(() => { load(); }, []);

  const submit = async (e) => {
    e.preventDefault();
    setErr(''); setMsg('');
    try {
      await bloodCentreService.bookAppointment({ ...form, centre_id: Number(form.centre_id) });
      setMsg('Blood centre appointment booked.');
      load();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to book appointment.');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-surface-900">Blood Centre Appeals & Appointments</h1>
        <p className="text-sm text-surface-500">View active low-stock appeals and schedule donations with approved blood centres (cooldown & eligibility enforced).</p>
      </div>
      {msg && <Alert type="success" message={msg} />}
      {err && <Alert type="error" message={err} />}

      {appeals.length > 0 && (
        <Card className="p-5 space-y-2">
          <h2 className="text-base font-bold text-surface-900">Open Low-Stock Appeals</h2>
          {appeals.map((a) => (
            <div key={a.id} className="text-xs border border-amber-200 bg-amber-50/50 rounded-lg p-3 flex justify-between items-center">
              <span><strong>{a.centre_name}</strong> ({a.city}) — {a.blood_group} ({a.component.toUpperCase()}) • {a.units_needed}u needed</span>
              <Badge color="warning">Open Appeal</Badge>
            </div>
          ))}
        </Card>
      )}

      <Card className="p-5">
        <h2 className="text-base font-bold text-surface-900 mb-3">Book Donation Appointment</h2>
        <form onSubmit={submit} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <select value={form.centre_id} onChange={(e) => setForm({ ...form, centre_id: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm" required>
            <option value="">Select Blood Centre</option>
            {centres.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.city})</option>)}
          </select>
          <input type="datetime-local" value={form.scheduled_at} onChange={(e) => setForm({ ...form, scheduled_at: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm" required />
          <input type="text" placeholder="Optional notes" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm" />
          <Button type="submit" size="sm">Book Appointment</Button>
        </form>
      </Card>

      <Card className="p-5 space-y-2">
        <h2 className="text-base font-bold text-surface-900">My Appointments ({appointments.length})</h2>
        {appointments.map((a) => (
          <div key={a.id} className="text-xs border-b border-surface-100 py-2 flex justify-between">
            <span>{a.centre_name} ({a.centre_city}) • {new Date(a.scheduled_at).toLocaleString('en-IN')}</span>
            <Badge color={a.status === 'completed' ? 'success' : 'info'}>{a.status}</Badge>
          </div>
        ))}
      </Card>
    </div>
  );
}
