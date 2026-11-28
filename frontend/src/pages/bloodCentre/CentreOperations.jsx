import { useEffect, useState } from 'react';
import bloodCentreService from '../../services/bloodCentreService';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import Alert from '../../components/ui/Alert';

export default function CentreOperations() {
  const [donations, setDonations] = useState([]);
  const [appeals, setAppeals] = useState([]);
  const [appointments, setAppointments] = useState([]);
  const [staffList, setStaffList] = useState([]);
  const [refs, setRefs] = useState({});
  const [appealForm, setAppealForm] = useState({ blood_group: 'O+', component: 'whole_blood', units_needed: 3, message: '' });
  const [staffForm, setStaffForm] = useState({ full_name: '', email: '', password: '', staff_role: 'verification_officer' });
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const loadAll = async () => {
    try {
      const [aRes, apRes, sRes] = await Promise.all([
        bloodCentreService.getAppeals(),
        bloodCentreService.getAppointments(),
        bloodCentreService.getStaff(),
      ]);
      setAppeals(aRes.data);
      setAppointments(apRes.data);
      setStaffList(sRes.data);
      try {
        const dRes = await bloodCentreService.getPendingDonations();
        setDonations(dRes.data);
      } catch {
        setDonations([]);
      }
    } catch (e) {
      setErr(e.response?.data?.detail || 'Failed to load centre operations.');
    }
  };

  useEffect(() => { loadAll(); }, []);

  const verifyDonation = async (id) => {
    setErr(''); setMsg('');
    try {
      const res = await bloodCentreService.verifyDonation(id, {
        blood_bank_reference: refs[id] || `BBC-${id}`,
        units_donated: 1,
      });
      setMsg(res.data.message);
      loadAll();
    } catch (e) {
      setErr(e.response?.data?.detail || 'Verification failed.');
    }
  };

  const submitAppeal = async (e) => {
    e.preventDefault();
    setErr(''); setMsg('');
    try {
      const res = await bloodCentreService.createAppeal({ ...appealForm, units_needed: Number(appealForm.units_needed) });
      setMsg(`Appeal created; ${res.data.notified_donors} eligible consented donor(s) notified.`);
      loadAll();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to publish appeal.');
    }
  };

  const addStaff = async (e) => {
    e.preventDefault();
    setErr(''); setMsg('');
    try {
      await bloodCentreService.addStaff(staffForm);
      setStaffForm({ full_name: '', email: '', password: '', staff_role: 'verification_officer' });
      setMsg('Authorized staff member added.');
      loadAll();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to add staff member.');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-surface-900">Verification, Appeals & Staff</h1>
        <p className="text-sm text-surface-500">Verify actual donations (auto-generates QR certificates & syncs cooldowns), publish low-stock appeals, and manage staff.</p>
      </div>
      {msg && <Alert type="success" message={msg} />}
      {err && <Alert type="error" message={err} />}

      <Card className="p-5 space-y-3">
        <h2 className="text-base font-bold text-surface-900">Pending Donations to Verify ({donations.length})</h2>
        {donations.length === 0 ? <p className="text-xs text-surface-500">No pending donations assigned to this centre.</p> : donations.map((d) => (
          <div key={d.id} className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border border-surface-200 rounded-xl p-3">
            <div className="text-xs">
              <span className="font-bold text-surface-900">#{d.id} • {d.donor_name}</span> ({d.blood_group}, {d.units_donated}u on {d.donation_date})
            </div>
            <div className="flex gap-2">
              <input type="text" placeholder="Ref No." value={refs[d.id] || ''} onChange={(e) => setRefs({ ...refs, [d.id]: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-1 text-xs" />
              <Button size="sm" onClick={() => verifyDonation(d.id)}>Verify & Issue Cert</Button>
            </div>
          </div>
        ))}
      </Card>

      <Card className="p-5 space-y-4">
        <h2 className="text-base font-bold text-surface-900">Publish Low-Stock Donation Appeal</h2>
        <form onSubmit={submitAppeal} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <select value={appealForm.blood_group} onChange={(e) => setAppealForm({ ...appealForm, blood_group: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm">
            {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map((g) => <option key={g} value={g}>{g}</option>)}
          </select>
          <input type="number" min="1" value={appealForm.units_needed} onChange={(e) => setAppealForm({ ...appealForm, units_needed: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm" />
          <input type="text" placeholder="Appeal message" value={appealForm.message} onChange={(e) => setAppealForm({ ...appealForm, message: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm" />
          <Button type="submit" size="sm">Publish Appeal</Button>
        </form>
        <div className="text-xs text-surface-600">Open/Past Appeals: {appeals.length} • Scheduled Appointments: {appointments.length}</div>
      </Card>

      <Card className="p-5 space-y-4">
        <h2 className="text-base font-bold text-surface-900">Authorized Staff ({staffList.length})</h2>
        <form onSubmit={addStaff} className="grid grid-cols-1 sm:grid-cols-5 gap-3 items-end">
          <input type="text" placeholder="Full Name" value={staffForm.full_name} onChange={(e) => setStaffForm({ ...staffForm, full_name: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm" required />
          <input type="email" placeholder="Staff Email" value={staffForm.email} onChange={(e) => setStaffForm({ ...staffForm, email: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm" required />
          <input type="password" placeholder="Password" value={staffForm.password} onChange={(e) => setStaffForm({ ...staffForm, password: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm" required />
          <select value={staffForm.staff_role} onChange={(e) => setStaffForm({ ...staffForm, staff_role: e.target.value })} className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm">
            <option value="verification_officer">Verification Officer</option>
            <option value="inventory_manager">Inventory Manager</option>
            <option value="centre_admin">Centre Admin</option>
          </select>
          <Button type="submit" size="sm">Add Staff</Button>
        </form>
        <div className="space-y-1.5">
          {staffList.map((s) => (
            <div key={s.id} className="flex items-center justify-between text-xs border-b border-surface-100 py-1.5">
              <span>{s.full_name} ({s.email})</span>
              <Badge color={s.is_active ? 'info' : 'surface'}>{s.staff_role}</Badge>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
