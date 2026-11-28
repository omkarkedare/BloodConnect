import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import adminService from '../../services/adminService';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import Alert from '../../components/ui/Alert';
import Spinner from '../../components/ui/Spinner';

export default function ManageBloodCentres() {
  const [centres, setCentres] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = () => {
    setLoading(true);
    adminService
      .getBloodCentres()
      .then((res) => setCentres(res.data))
      .catch((err) => setError(err.response?.data?.detail || 'Failed to load blood centres.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  const act = async (fn) => {
    setError('');
    try {
      await fn();
      load();
    } catch (err) {
      setError(err.response?.data?.detail || 'Action failed.');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-surface-900">Blood Centre Oversight & Licence Approval</h1>
        <p className="text-sm text-surface-500">Verify blood bank licences before enabling inventory and request routing.</p>
      </div>
      {error && <Alert type="error" message={error} />}
      {loading ? <div className="flex justify-center py-8"><Spinner /></div> : (
        <div className="space-y-3">
          {centres.length === 0 ? <Card className="p-6 text-sm text-surface-500">No registered blood centres.</Card> : centres.map((c) => (
            <Card key={c.id} className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-bold text-surface-900">{c.name}</span>
                  <Badge color={c.status === 'approved' ? 'success' : c.status === 'pending_approval' ? 'warning' : 'error'}>
                    {c.status.replace('_', ' ')}
                  </Badge>
                </div>
                <p className="text-xs text-surface-600 mt-1">
                  Licence: {c.licence_number} {c.licence_expiry_date ? `(Exp: ${c.licence_expiry_date})` : ''} • {c.city}{c.state ? `, ${c.state}` : ''}
                </p>
              </div>
              <div className="flex gap-2 flex-wrap">
                <Link to={`/admin/blood-centres/${c.id}`}>
                  <Button size="sm" variant="outline">View Blood Centre</Button>
                </Link>
                {c.status === 'pending_approval' && (
                  <>
                    <Button size="sm" onClick={() => act(() => adminService.approveBloodCentre(c.id))}>Approve</Button>
                    <Button size="sm" variant="outline" onClick={() => act(() => adminService.rejectBloodCentre(c.id, 'Licence verification failed'))}>Reject</Button>
                  </>
                )}
                {c.status === 'approved' && (
                  <Button size="sm" variant="outline" onClick={() => act(() => adminService.suspendBloodCentre(c.id, 'Administrative compliance review'))}>Suspend</Button>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
