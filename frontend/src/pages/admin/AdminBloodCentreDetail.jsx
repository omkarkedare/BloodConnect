import { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import adminService from '../../services/adminService';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import Alert from '../../components/ui/Alert';
import Spinner from '../../components/ui/Spinner';

export default function AdminBloodCentreDetail() {
  const { id } = useParams();
  const [centre, setCentre] = useState(null);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [reportLoading, setReportLoading] = useState(false);

  useEffect(() => {
    setLoading(true);
    setError('');
    Promise.all([
      adminService.getBloodCentreDetail(id),
      adminService.getBloodCentreDonations(id),
    ])
      .then(([centreRes, donRes]) => {
        setCentre(centreRes.data);
        setReport(donRes.data);
      })
      .catch((err) => setError(err.response?.data?.detail || 'Failed to load blood centre details.'))
      .finally(() => setLoading(false));
  }, [id]);

  const loadDonations = () => {
    setReportLoading(true);
    const params = {};
    if (dateFrom) params.date_from = dateFrom;
    if (dateTo) params.date_to = dateTo;
    adminService
      .getBloodCentreDonations(id, params)
      .then((res) => setReport(res.data))
      .catch((err) => setError(err.response?.data?.detail || 'Failed to load donation report.'))
      .finally(() => setReportLoading(false));
  };

  const clearFilters = () => {
    setDateFrom('');
    setDateTo('');
    setReportLoading(true);
    adminService
      .getBloodCentreDonations(id)
      .then((res) => setReport(res.data))
      .catch((err) => setError(err.response?.data?.detail || 'Failed to load donation report.'))
      .finally(() => setReportLoading(false));
  };

  const statusColor = (s) =>
    s === 'approved' ? 'success' : s === 'pending_approval' ? 'warning' : 'error';

  const donStatusColor = (s) =>
    s === 'verified' ? 'success' : s === 'pending' ? 'warning' : 'error';

  if (loading) {
    return (
      <div className="flex justify-center py-16">
        <Spinner />
      </div>
    );
  }

  if (error && !centre) {
    return (
      <div className="space-y-4">
        <Alert type="error" message={error} />
        <Link to="/admin/blood-centres">
          <Button size="sm" variant="outline">← Back to Blood Centres</Button>
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-surface-900">{centre.name}</h1>
          <p className="text-sm text-surface-500">Blood Centre ID: {centre.id}</p>
        </div>
        <Link to="/admin/blood-centres">
          <Button size="sm" variant="outline">← Back to Blood Centres</Button>
        </Link>
      </div>

      {error && <Alert type="error" message={error} />}

      {/* Centre Details */}
      <Card className="p-6 space-y-4">
        <h2 className="text-lg font-bold text-surface-900">Centre Information</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          <div>
            <p className="text-xs font-semibold text-surface-500 uppercase tracking-wide">Centre Name</p>
            <p className="text-sm font-medium text-surface-900 mt-0.5">{centre.name}</p>
          </div>
          <div>
            <p className="text-xs font-semibold text-surface-500 uppercase tracking-wide">Approval Status</p>
            <div className="mt-0.5">
              <Badge color={statusColor(centre.status)}>
                {centre.status.replace(/_/g, ' ').toUpperCase()}
              </Badge>
            </div>
          </div>
          <div>
            <p className="text-xs font-semibold text-surface-500 uppercase tracking-wide">Contact Person</p>
            <p className="text-sm text-surface-900 mt-0.5">{centre.contact_person || 'N/A'}</p>
          </div>
          <div>
            <p className="text-xs font-semibold text-surface-500 uppercase tracking-wide">Phone Number</p>
            <p className="text-sm text-surface-900 mt-0.5">
              {centre.contact_phone ? (
                <a href={`tel:${centre.contact_phone}`} className="text-primary-600 hover:underline">{centre.contact_phone}</a>
              ) : 'N/A'}
            </p>
          </div>
          <div>
            <p className="text-xs font-semibold text-surface-500 uppercase tracking-wide">Email</p>
            <p className="text-sm text-surface-900 mt-0.5">
              {centre.email ? (
                <a href={`mailto:${centre.email}`} className="text-primary-600 hover:underline">{centre.email}</a>
              ) : 'N/A'}
            </p>
          </div>
          <div>
            <p className="text-xs font-semibold text-surface-500 uppercase tracking-wide">Licence</p>
            <p className="text-sm text-surface-900 mt-0.5">
              {centre.licence_number}
              {centre.licence_expiry_date && <span className="text-surface-500 ml-1">(Exp: {centre.licence_expiry_date})</span>}
            </p>
          </div>
          <div className="sm:col-span-2 lg:col-span-3">
            <p className="text-xs font-semibold text-surface-500 uppercase tracking-wide">Complete Address</p>
            <p className="text-sm text-surface-900 mt-0.5">
              {[centre.address, centre.city, centre.state].filter(Boolean).join(', ')}
            </p>
          </div>
        </div>
        {centre.rejection_reason && (
          <div className="p-3 bg-red-50 border border-red-200 rounded-lg">
            <p className="text-xs font-semibold text-red-800">Rejection / Suspension Reason:</p>
            <p className="text-sm text-red-700 mt-0.5">{centre.rejection_reason}</p>
          </div>
        )}
      </Card>

      {/* Donation Report */}
      <Card className="p-6 space-y-4">
        <h2 className="text-lg font-bold text-surface-900">Donation Report</h2>

        {/* Summary Stats */}
        {report && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="p-3 rounded-lg bg-green-50 border border-green-200 text-center">
              <p className="text-2xl font-bold text-green-700">{report.total_verified}</p>
              <p className="text-xs font-medium text-green-600 mt-0.5">Verified Donations</p>
            </div>
            <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-center">
              <p className="text-2xl font-bold text-amber-700">{report.total_pending}</p>
              <p className="text-xs font-medium text-amber-600 mt-0.5">Pending Verifications</p>
            </div>
            <div className="p-3 rounded-lg bg-blue-50 border border-blue-200 text-center">
              <p className="text-2xl font-bold text-blue-700">{report.total_certificates}</p>
              <p className="text-xs font-medium text-blue-600 mt-0.5">Certificates Issued</p>
            </div>
            <div className="p-3 rounded-lg bg-surface-50 border border-surface-200 text-center">
              <p className="text-2xl font-bold text-surface-700">{report.total_donations}</p>
              <p className="text-xs font-medium text-surface-500 mt-0.5">Total Donations</p>
            </div>
          </div>
        )}

        {/* Date Filters */}
        <div className="flex flex-wrap items-end gap-3 p-3 bg-surface-50 rounded-lg border border-surface-200">
          <div>
            <label className="block text-xs font-semibold text-surface-700 mb-1">From Date</label>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="border border-surface-300 rounded-lg px-2.5 py-1.5 text-sm bg-white"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-surface-700 mb-1">To Date</label>
            <input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="border border-surface-300 rounded-lg px-2.5 py-1.5 text-sm bg-white"
            />
          </div>
          <Button size="sm" onClick={loadDonations} disabled={reportLoading}>
            {reportLoading ? 'Loading...' : 'Apply Filter'}
          </Button>
          {(dateFrom || dateTo) && (
            <Button size="sm" variant="outline" onClick={clearFilters} disabled={reportLoading}>
              Clear
            </Button>
          )}
        </div>

        {/* Donation History Table */}
        {reportLoading ? (
          <div className="flex justify-center py-6"><Spinner /></div>
        ) : report && report.donations.length === 0 ? (
          <p className="text-sm text-surface-500 py-4">No donation records found for this centre{(dateFrom || dateTo) ? ' in the selected date range' : ''}.</p>
        ) : report && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-surface-200 text-left">
                  <th className="py-2.5 px-3 text-xs font-semibold text-surface-500 uppercase">ID</th>
                  <th className="py-2.5 px-3 text-xs font-semibold text-surface-500 uppercase">Donor</th>
                  <th className="py-2.5 px-3 text-xs font-semibold text-surface-500 uppercase">Blood Group</th>
                  <th className="py-2.5 px-3 text-xs font-semibold text-surface-500 uppercase">Units</th>
                  <th className="py-2.5 px-3 text-xs font-semibold text-surface-500 uppercase">Date</th>
                  <th className="py-2.5 px-3 text-xs font-semibold text-surface-500 uppercase">Status</th>
                  <th className="py-2.5 px-3 text-xs font-semibold text-surface-500 uppercase">Certificate</th>
                </tr>
              </thead>
              <tbody>
                {report.donations.map((d) => (
                  <tr key={d.id} className="border-b border-surface-100 hover:bg-surface-50">
                    <td className="py-2 px-3 text-surface-700">#{d.id}</td>
                    <td className="py-2 px-3 text-surface-900 font-medium">{d.donor_name || 'Unknown'}</td>
                    <td className="py-2 px-3"><Badge color="primary">{d.blood_group}</Badge></td>
                    <td className="py-2 px-3 text-surface-700">{d.units_donated}</td>
                    <td className="py-2 px-3 text-surface-700">{d.donation_date || 'N/A'}</td>
                    <td className="py-2 px-3">
                      <Badge color={donStatusColor(d.status)}>{d.status.toUpperCase()}</Badge>
                    </td>
                    <td className="py-2 px-3 text-surface-600 text-xs">{d.certificate_id || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
