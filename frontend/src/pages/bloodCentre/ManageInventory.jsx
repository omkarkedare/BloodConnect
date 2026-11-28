import { useEffect, useState } from 'react';
import bloodCentreService from '../../services/bloodCentreService';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import Alert from '../../components/ui/Alert';
import Spinner from '../../components/ui/Spinner';

const COMPONENTS = ['whole_blood', 'prbc', 'ffp', 'platelets', 'cryo'];
const BLOOD_GROUPS = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'];

export default function ManageInventory() {
  const [batches, setBatches] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [form, setForm] = useState({
    blood_group: 'O+',
    component: 'whole_blood',
    units_total: 1,
    collection_date: new Date().toISOString().split('T')[0],
    expiry_date: '',
    batch_code: '',
    screening_status: 'unscreened',
  });

  const load = () => {
    setLoading(true);
    bloodCentreService
      .getInventory()
      .then((res) => setBatches(res.data))
      .catch((err) => setError(err.response?.data?.detail || 'Failed to load inventory.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  const handleCreate = async (e) => {
    e.preventDefault();
    setError('');
    try {
      await bloodCentreService.addBatch({ ...form, units_total: Number(form.units_total) });
      setForm({ ...form, batch_code: '', units_total: 1 });
      load();
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to add inventory batch.');
    }
  };

  const handleScreen = async (batchId, status) => {
    setError('');
    try {
      await bloodCentreService.screenBatch(batchId, { screening_status: status });
      load();
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to update screening status.');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-surface-900">Component-Wise Inventory</h1>
        <p className="text-sm text-surface-500">Unscreened and expired units never count as usable stock. Near-expiry warnings trigger at 7 days or less.</p>
      </div>
      {error && <Alert type="error" message={error} />}

      <Card className="p-5">
        <h2 className="text-base font-bold text-surface-900 mb-3">Add Component Batch</h2>
        <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-7 gap-3 items-end">
          <div>
            <label className="block text-xs font-medium text-surface-600 mb-1">Blood Group</label>
            <select value={form.blood_group} onChange={(e) => setForm({ ...form, blood_group: e.target.value })} className="w-full border border-surface-300 rounded-lg px-2.5 py-2 text-sm">
              {BLOOD_GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-surface-600 mb-1">Component</label>
            <select value={form.component} onChange={(e) => setForm({ ...form, component: e.target.value })} className="w-full border border-surface-300 rounded-lg px-2.5 py-2 text-sm">
              {COMPONENTS.map((c) => <option key={c} value={c}>{c.toUpperCase()}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-surface-600 mb-1">Units</label>
            <input type="number" min="1" value={form.units_total} onChange={(e) => setForm({ ...form, units_total: e.target.value })} className="w-full border border-surface-300 rounded-lg px-2.5 py-2 text-sm" required />
          </div>
          <div>
            <label className="block text-xs font-medium text-surface-600 mb-1">Collected</label>
            <input type="date" value={form.collection_date} onChange={(e) => setForm({ ...form, collection_date: e.target.value })} className="w-full border border-surface-300 rounded-lg px-2.5 py-2 text-sm" required />
          </div>
          <div>
            <label className="block text-xs font-medium text-surface-600 mb-1">Expiry</label>
            <input type="date" value={form.expiry_date} onChange={(e) => setForm({ ...form, expiry_date: e.target.value })} className="w-full border border-surface-300 rounded-lg px-2.5 py-2 text-sm" required />
          </div>
          <div>
            <label className="block text-xs font-medium text-surface-600 mb-1">Batch Code</label>
            <input type="text" value={form.batch_code} onChange={(e) => setForm({ ...form, batch_code: e.target.value })} placeholder="BC-001" className="w-full border border-surface-300 rounded-lg px-2.5 py-2 text-sm" required />
          </div>
          <Button type="submit" size="sm">Add Batch</Button>
        </form>
      </Card>

      {loading ? <div className="flex justify-center py-8"><Spinner /></div> : batches.length === 0 ? (
        <Card className="p-6 text-sm text-surface-500">No inventory batches recorded yet. Add your first component batch above.</Card>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-surface-50 text-xs uppercase text-surface-500">
              <tr>
                <th className="px-4 py-3">Batch</th>
                <th className="px-4 py-3">Group / Component</th>
                <th className="px-4 py-3">Usable / Total</th>
                <th className="px-4 py-3">Expiry</th>
                <th className="px-4 py-3">Screening</th>
                <th className="px-4 py-3">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-100">
              {batches.map((b) => (
                <tr key={b.id}>
                  <td className="px-4 py-3 font-mono text-xs">{b.batch_code}</td>
                  <td className="px-4 py-3 font-semibold">{b.blood_group} • {b.component.toUpperCase()}</td>
                  <td className="px-4 py-3">{b.usable_units} usable / {b.units_total} total ({b.units_reserved} rsv, {b.units_issued} iss)</td>
                  <td className="px-4 py-3">
                    <span>{b.expiry_date}</span>
                    {b.is_expired && <Badge color="error" className="ml-2">Expired</Badge>}
                    {!b.is_expired && b.is_near_expiry && <Badge color="warning" className="ml-2">Near Expiry ({b.days_to_expiry}d)</Badge>}
                  </td>
                  <td className="px-4 py-3">
                    <Badge color={b.screening_status === 'passed' ? 'success' : b.screening_status === 'failed' ? 'error' : 'warning'}>
                      {b.screening_status}
                    </Badge>
                  </td>
                  <td className="px-4 py-3 space-x-2">
                    {b.screening_status === 'unscreened' && (
                      <>
                        <Button size="sm" variant="outline" onClick={() => handleScreen(b.id, 'passed')}>Pass</Button>
                        <Button size="sm" variant="outline" onClick={() => handleScreen(b.id, 'failed')}>Quarantine</Button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
