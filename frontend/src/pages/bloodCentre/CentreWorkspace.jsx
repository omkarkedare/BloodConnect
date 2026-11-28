import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import bloodCentreService from '../../services/bloodCentreService';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import Alert from '../../components/ui/Alert';
import Spinner from '../../components/ui/Spinner';
import DonationCertificateModal from '../../components/donor/DonationCertificateModal';

export default function CentreWorkspace({ section, defaultApptTab = 'pending' }) {
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [requests, setRequests] = useState([]);
  const [donors, setDonors] = useState([]);
  const [donorFilters, setDonorFilters] = useState({ blood_group: '', city: '' });
  const [appointments, setAppointments] = useState([]);
  const [donations, setDonations] = useState([]);
  const [refs, setRefs] = useState({});
  const [selectedCertDonationId, setSelectedCertDonationId] = useState(null);
  const [reports, setReports] = useState(null);
  const [appeals, setAppeals] = useState([]);
  const [appealForm, setAppealForm] = useState({ blood_group: 'O+', component: 'whole_blood', units_needed: 3, message: '' });
  const [staffList, setStaffList] = useState([]);
  const [staffForm, setStaffForm] = useState({ full_name: '', email: '', password: '', staff_role: 'verification_officer' });
  const [settingsForm, setSettingsForm] = useState({ contact_phone: '', address: '', city: '', state: '' });
  const [centreMeta, setCentreMeta] = useState(null);
  const [apptTab, setApptTab] = useState(defaultApptTab); // 'pending' | 'upcoming' | 'history'
  const [apptDetail, setApptDetail] = useState(null);
  const [busyApptId, setBusyApptId] = useState(null);
  const [rejectApptId, setRejectApptId] = useState(null);
  const [rejectApptReason, setRejectApptReason] = useState('');
  const [completeApptId, setCompleteApptId] = useState(null);
  const [completeForm, setCompleteForm] = useState({
    blood_bank_reference: '',
    blood_group: 'O+',
    units_donated: 1,
    donation_date: new Date().toISOString().split('T')[0],
    notes: '',
  });
  const [confirmingReqId, setConfirmingReqId] = useState(null);

  const loadSection = async () => {
    setLoading(true);
    setErr('');
    try {
      if (section === 'requests') {
        const res = await bloodCentreService.getMatchingRequests();
        setRequests(res.data || []);
      } else if (section === 'donor-finder') {
        const params = {};
        if (donorFilters.blood_group) params.blood_group = donorFilters.blood_group;
        if (donorFilters.city.trim()) params.city = donorFilters.city.trim();
        const res = await bloodCentreService.discoverDonors(params);
        setDonors(res.data || []);
      } else if (section === 'appointments') {
        const [apptRes, donRes] = await Promise.all([
          bloodCentreService.getAppointments(),
          bloodCentreService.getDonations().catch(() => ({ data: [] })),
        ]);
        setAppointments(apptRes.data || []);
        setDonations(donRes.data || []);
      } else if (section === 'reports') {
        const res = await bloodCentreService.getReports();
        setReports(res.data);
      } else if (section === 'appeals') {
        const res = await bloodCentreService.getAppeals();
        setAppeals(res.data || []);
      } else if (section === 'staff') {
        const res = await bloodCentreService.getStaff();
        setStaffList(res.data || []);
      } else if (section === 'settings') {
        const res = await bloodCentreService.getMyCentre();
        setCentreMeta(res.data);
        setSettingsForm({
          contact_phone: res.data.contact_phone || '',
          address: res.data.address || '',
          city: res.data.city || '',
          state: res.data.state || '',
        });
      }
    } catch (e) {
      setErr(e.response?.data?.detail || `Failed to load ${section}.`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setApptTab(defaultApptTab);
  }, [defaultApptTab]);

  useEffect(() => {
    loadSection();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [section]);

  const confirmIncomingRequest = async (requestId) => {
    setErr('');
    setMsg('');
    setConfirmingReqId(requestId);
    try {
      await bloodCentreService.confirmRequest(requestId);
      setMsg(`Request #${requestId} confirmed/acknowledged. No inventory was deducted; reserve stock separately in Reservations.`);
      loadSection();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to confirm request.');
    } finally {
      setConfirmingReqId(null);
    }
  };

  const handleViewApptDetail = async (id) => {
    setErr('');
    try {
      const res = await bloodCentreService.getAppointmentDetail(id);
      setApptDetail(res.data);
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to load appointment details.');
    }
  };

  const handleAcceptAppt = async (id) => {
    if (busyApptId === id) return;
    setBusyApptId(id);
    setErr('');
    setMsg('');
    try {
      await bloodCentreService.acceptAppointment(id);
      setMsg(`Appointment #${id} accepted and moved to Upcoming Donations. No donation record or certificate created yet.`);
      if (apptDetail?.id === id) setApptDetail(null);
      loadSection();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to accept appointment.');
    } finally {
      setBusyApptId(null);
    }
  };

  const handleRejectAppt = async (e) => {
    e.preventDefault();
    if (!rejectApptId || busyApptId === rejectApptId) return;
    setBusyApptId(rejectApptId);
    setErr('');
    setMsg('');
    try {
      await bloodCentreService.rejectAppointment(rejectApptId, { reason: rejectApptReason.trim() });
      setMsg(`Appointment #${rejectApptId} rejected and donor notified.`);
      setRejectApptId(null);
      setRejectApptReason('');
      loadSection();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to reject appointment.');
    } finally {
      setBusyApptId(null);
    }
  };

  const handleCompleteApptDonation = async (e) => {
    e.preventDefault();
    if (!completeApptId || busyApptId === completeApptId) return;
    setBusyApptId(completeApptId);
    setErr('');
    setMsg('');
    try {
      const res = await bloodCentreService.completeAppointmentDonation(completeApptId, {
        ...completeForm,
        units_donated: Number(completeForm.units_donated) || 1,
      });
      setMsg(res.data.message);
      setCompleteApptId(null);
      setApptDetail(null);
      loadSection();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to complete and verify donation.');
    } finally {
      setBusyApptId(null);
    }
  };

  const verifyDonation = async (id) => {
    setErr('');
    setMsg('');
    try {
      const res = await bloodCentreService.verifyDonation(id, {
        blood_bank_reference: refs[id] || `BBC-${id}`,
        units_donated: 1,
      });
      setMsg(res.data.message);
      loadSection();
    } catch (e) {
      setErr(e.response?.data?.detail || 'Verification failed.');
    }
  };

  const submitAppeal = async (e) => {
    e.preventDefault();
    setErr('');
    setMsg('');
    try {
      const res = await bloodCentreService.createAppeal({ ...appealForm, units_needed: Number(appealForm.units_needed) });
      setMsg(`Appeal created; ${res.data.notified_donors} eligible consented donor(s) notified.`);
      loadSection();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to publish appeal.');
    }
  };

  const addStaff = async (e) => {
    e.preventDefault();
    setErr('');
    setMsg('');
    try {
      await bloodCentreService.addStaff(staffForm);
      setStaffForm({ full_name: '', email: '', password: '', staff_role: 'verification_officer' });
      setMsg('Authorized staff member added.');
      loadSection();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to add staff member.');
    }
  };

  const toggleStaffActive = async (staffMember) => {
    setErr('');
    setMsg('');
    try {
      await bloodCentreService.updateStaff(staffMember.id, { is_active: !staffMember.is_active });
      setMsg(`Staff member ${staffMember.full_name} ${staffMember.is_active ? 'deactivated' : 'activated'}.`);
      loadSection();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to update staff status.');
    }
  };

  const saveSettings = async (e) => {
    e.preventDefault();
    setErr('');
    setMsg('');
    try {
      const res = await bloodCentreService.updateMyCentre(settingsForm);
      setCentreMeta(res.data);
      setMsg('Blood centre operational settings updated.');
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to update settings.');
    }
  };

  const titles = {
    requests: ['Matching Blood Requests', 'Open patient requests in your city or linked to your centre reservations.'],
    'donor-finder': ['Eligible Donor Finder', 'Discover available, cooldown-cleared donors without exposing private contact details.'],
    appointments: ['Appointments & Donations', 'Manage pending appointments, upcoming donations, donation verification, and issued certificates.'],
    reports: ['Centre Operational Reports', 'Inventory distribution, reservation outcomes, and verified donations summary.'],
    appeals: ['Low-Stock Donation Appeals', 'Publish targeted low-stock appeals to eligible consented donors.'],
    staff: ['Authorized Staff', 'Manage centre staff accounts and operational permissions.'],
    settings: ['Centre Settings', 'Update blood centre operational contact and address information.'],
  };
  const [title, subtitle] = titles[section] || ['Blood Centre', ''];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-surface-900">{title}</h1>
        <p className="text-sm text-surface-500">{subtitle}</p>
      </div>
      {msg && <Alert type="success" message={msg} />}
      {err && <Alert type="error" message={err} />}
      {loading ? <div className="flex justify-center py-8"><Spinner /></div> : (
        <>
          {section === 'requests' && (
            <div className="space-y-3">
              {requests.length === 0 ? <Card className="p-6 text-sm text-surface-500">No matching open requests right now.</Card> : requests.map((r) => (
                <Card key={r.id} className="p-4 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-bold text-surface-900">Request #{r.id} • {r.blood_group} ({String(r.component || 'whole_blood').toUpperCase()})</span>
                      <Badge color={r.urgency === 'critical' ? 'error' : r.urgency === 'urgent' ? 'warning' : 'info'}>{String(r.urgency).toUpperCase()}</Badge>
                      <Badge color="surface">{String(r.status || 'open').replace(/_/g, ' ').toUpperCase()}</Badge>
                      {r.is_confirmed && <Badge color="success">Accepted by Centre</Badge>}
                      {r.is_rejected && <Badge color="error">Rejected</Badge>}
                      {r.reservation_status && r.reservation_status !== 'declined' && (
                        <Badge color="primary">Reservation: {r.reservation_status.replace(/_/g, ' ')}</Badge>
                      )}
                    </div>
                    <p className="text-xs text-surface-600 mt-1">
                      Required Units: {r.units_needed} • Patient&apos;s Required Blood Location: {[r.hospital_name, r.hospital_address, r.city].filter(Boolean).join(', ')}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <Link to={`/blood-centre/requests/${r.id}`}>
                      <Button size="sm">View Details</Button>
                    </Link>
                  </div>
                </Card>
              ))}
            </div>
          )}

          {section === 'donor-finder' && (
            <div className="space-y-4">
              <Card className="p-4 flex flex-wrap gap-3 items-end">
                <div>
                  <label className="block text-xs font-semibold text-surface-700 mb-1">Blood Group</label>
                  <select value={donorFilters.blood_group} onChange={(e) => setDonorFilters({ ...donorFilters, blood_group: e.target.value })} className="border border-surface-300 rounded-lg px-3 py-2 text-sm">
                    <option value="">All Groups</option>
                    {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map((bg) => <option key={bg} value={bg}>{bg}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-surface-700 mb-1">City</label>
                  <input value={donorFilters.city} onChange={(e) => setDonorFilters({ ...donorFilters, city: e.target.value })} placeholder="Filter city" className="border border-surface-300 rounded-lg px-3 py-2 text-sm" />
                </div>
                <Button size="sm" onClick={loadSection}>Search Eligible Donors</Button>
                {(donorFilters.blood_group || donorFilters.city) && (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      setDonorFilters({ blood_group: '', city: '' });
                      bloodCentreService.discoverDonors({}).then((res) => setDonors(res.data || [])).catch(() => {});
                    }}
                  >
                    Clear Filters
                  </Button>
                )}
              </Card>
              {donors.length === 0 ? <Card className="p-6 text-sm text-surface-500">No eligible consented donors matched your filters.</Card> : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {donors.map((d) => (
                    <Card key={d.donor_id} className="p-4 flex items-center justify-between">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-surface-900">{d.display_name}</span>
                          <Badge color="primary">{d.blood_group}</Badge>
                        </div>
                        <p className="text-xs text-surface-600 mt-1">
                          {d.city} • Status: {d.eligibility_status.replace(/_/g, ' ')}
                        </p>
                      </div>
                      <Badge color="success">Eligible</Badge>
                    </Card>
                  ))}
                </div>
              )}
            </div>
          )}

          {section === 'appointments' && (() => {
            const pendingAppts = appointments.filter((a) => a.status === 'scheduled');
            const upcomingAppts = appointments.filter((a) => a.status === 'accepted');
            const pendingDons = donations.filter((d) => d.status === 'pending');
            const verifiedDons = donations.filter((d) => d.status === 'verified');
            const currentAppts = apptTab === 'pending' ? pendingAppts : upcomingAppts;

            return (
              <div className="space-y-4">
                <div className="flex flex-wrap gap-2 border-b border-surface-200 pb-3">
                  {[
                    { key: 'pending', label: `Pending Appointments (${pendingAppts.length})` },
                    { key: 'upcoming', label: `Upcoming Donations (${upcomingAppts.length + pendingDons.length})` },
                    { key: 'history', label: `Donation History (${verifiedDons.length})` },
                  ].map((tab) => (
                    <button
                      key={tab.key}
                      type="button"
                      onClick={() => {
                        setApptTab(tab.key);
                        setApptDetail(null);
                        setCompleteApptId(null);
                        setRejectApptId(null);
                      }}
                      className={`px-3.5 py-2 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                        apptTab === tab.key
                          ? 'bg-primary-600 text-white'
                          : 'bg-surface-100 text-surface-700 hover:bg-surface-200'
                      }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>

                {apptDetail && (
                  <Card className="p-4 border-2 border-primary-200 bg-primary-50/30 space-y-2">
                    <div className="flex items-center justify-between">
                      <h3 className="font-bold text-surface-900 text-sm">
                        Appointment #{apptDetail.id} Details (Read-Only)
                      </h3>
                      <button type="button" onClick={() => setApptDetail(null)} className="text-xs text-surface-500 hover:text-surface-900 cursor-pointer">
                        Close
                      </button>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-surface-700">
                      <p><span className="font-semibold">Donor:</span> {apptDetail.donor_name || `Donor #${apptDetail.donor_id}`}</p>
                      <p><span className="font-semibold">Blood Group:</span> {apptDetail.donor_blood_group || 'N/A'}</p>
                      <p><span className="font-semibold">Phone:</span> {apptDetail.donor_phone || 'Not recorded'}</p>
                      <p><span className="font-semibold">City:</span> {apptDetail.donor_city || 'N/A'}</p>
                      <p><span className="font-semibold">Scheduled:</span> {new Date(apptDetail.scheduled_at).toLocaleString()}</p>
                      <p><span className="font-semibold">Status:</span> {apptDetail.status.toUpperCase()}</p>
                    </div>
                    {apptDetail.notes && <p className="text-xs text-surface-600"><span className="font-semibold">Notes:</span> {apptDetail.notes}</p>}
                  </Card>
                )}

                {apptTab === 'history' ? (
                  verifiedDons.length === 0 ? (
                    <Card className="p-6 text-sm text-surface-500">No completed &amp; verified donations recorded yet.</Card>
                  ) : (
                    <div className="space-y-3">
                      {verifiedDons.map((d) => (
                        <Card key={d.id} className="p-4 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
                          <div>
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-semibold text-surface-900">{d.donor_name || `Donor #${d.donor_id}`}</span>
                              <Badge color="primary">{d.blood_group}</Badge>
                              <Badge color="success">VERIFIED</Badge>
                            </div>
                            <p className="text-xs text-surface-600 mt-1">
                              {d.units_donated} unit(s) • Date: {d.donation_date} {d.certificate_id ? `• Cert: ${d.certificate_id}` : ''}
                            </p>
                          </div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <Button size="sm" variant="outline" onClick={() => setSelectedCertDonationId(d.id)}>
                              View Certificate
                            </Button>
                            <Button size="sm" onClick={() => setSelectedCertDonationId(d.id)}>
                              Download Certificate
                            </Button>
                            {d.certificate_id && (
                              <Link to={`/verify-certificate/${d.certificate_id}`} target="_blank">
                                <Button size="sm" variant="outline">QR Verification</Button>
                              </Link>
                            )}
                          </div>
                        </Card>
                      ))}
                    </div>
                  )
                ) : (apptTab === 'upcoming' ? (upcomingAppts.length === 0 && pendingDons.length === 0) : currentAppts.length === 0) ? (
                  <Card className="p-6 text-sm text-surface-500">
                    {apptTab === 'pending'
                      ? 'No pending donor appointments.'
                      : 'No accepted appointments or pending donations awaiting verification.'}
                  </Card>
                ) : (
                  <div className="space-y-3">
                    {apptTab === 'upcoming' && pendingDons.map((d) => (
                      <Card key={`don-${d.id}`} className="p-4 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
                        <div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="font-semibold text-surface-900">{d.donor_name || `Donor #${d.donor_id}`}</span>
                            <Badge color="primary">{d.blood_group}</Badge>
                            <Badge color="warning">PENDING VERIFICATION</Badge>
                          </div>
                          <p className="text-xs text-surface-600 mt-1">
                            {d.units_donated} unit(s) • Date: {d.donation_date}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <input value={refs[d.id] || ''} onChange={(e) => setRefs({ ...refs, [d.id]: e.target.value })} placeholder={`BBC-${d.id}`} className="border border-surface-300 rounded-lg px-2 py-1 text-xs" />
                          <Button size="sm" onClick={() => verifyDonation(d.id)}>Verify &amp; Issue Cert</Button>
                        </div>
                      </Card>
                    ))}
                    {currentAppts.map((a) => (
                      <Card key={a.id} className="p-4 space-y-3">
                        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
                          <div>
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-semibold text-surface-900">
                                Appointment #{a.id} • {a.donor_name || `Donor #${a.donor_id}`}
                              </span>
                              {a.donor_blood_group && <Badge color="primary">{a.donor_blood_group}</Badge>}
                              <Badge color={a.status === 'accepted' ? 'success' : a.status === 'scheduled' ? 'warning' : 'error'}>
                                {a.status.toUpperCase()}
                              </Badge>
                            </div>
                            <p className="text-xs text-surface-600 mt-0.5">
                              Scheduled: {new Date(a.scheduled_at).toLocaleString()} • {a.centre_name} {a.notes ? `• ${a.notes}` : ''}
                            </p>
                          </div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <Button size="sm" variant="outline" onClick={() => handleViewApptDetail(a.id)}>
                              View Details
                            </Button>
                            {a.status === 'scheduled' && (
                              <>
                                <Button size="sm" disabled={busyApptId === a.id} onClick={() => handleAcceptAppt(a.id)}>
                                  {busyApptId === a.id ? 'Accepting...' : 'Accept'}
                                </Button>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={busyApptId === a.id}
                                  onClick={() => {
                                    setRejectApptId(a.id);
                                    setRejectApptReason('');
                                  }}
                                >
                                  Reject
                                </Button>
                              </>
                            )}
                            {a.status === 'accepted' && (
                              <Button
                                size="sm"
                                disabled={busyApptId === a.id}
                                onClick={() => {
                                  setCompleteApptId(a.id);
                                  setCompleteForm({
                                    blood_bank_reference: `BBC-APT-${a.id}`,
                                    blood_group: a.donor_blood_group || 'O+',
                                    units_donated: 1,
                                    donation_date: new Date().toISOString().split('T')[0],
                                    notes: '',
                                  });
                                }}
                              >
                                Complete &amp; Verify Donation
                              </Button>
                            )}
                          </div>
                        </div>

                        {rejectApptId === a.id && (
                          <form onSubmit={handleRejectAppt} className="p-3 rounded-lg bg-red-50 border border-red-200 space-y-2">
                            <label className="block text-xs font-semibold text-red-900">Rejection Reason *</label>
                            <input
                              type="text"
                              required
                              minLength={3}
                              value={rejectApptReason}
                              onChange={(e) => setRejectApptReason(e.target.value)}
                              placeholder="e.g., Slot unavailable due to maintenance"
                              className="w-full border border-red-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
                            />
                            <div className="flex gap-2">
                              <Button type="submit" size="sm" disabled={busyApptId === a.id}>Confirm Reject</Button>
                              <Button type="button" size="sm" variant="outline" onClick={() => setRejectApptId(null)}>Cancel</Button>
                            </div>
                          </form>
                        )}

                        {completeApptId === a.id && (
                          <form onSubmit={handleCompleteApptDonation} className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 grid grid-cols-1 sm:grid-cols-4 gap-2.5 items-end">
                            <div>
                              <label className="block text-[11px] font-semibold text-emerald-950 mb-1">Blood Bank Ref *</label>
                              <input
                                type="text"
                                required
                                minLength={3}
                                value={completeForm.blood_bank_reference}
                                onChange={(e) => setCompleteForm({ ...completeForm, blood_bank_reference: e.target.value })}
                                className="w-full border border-emerald-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
                              />
                            </div>
                            <div>
                              <label className="block text-[11px] font-semibold text-emerald-950 mb-1">Blood Group *</label>
                              <select
                                value={completeForm.blood_group}
                                onChange={(e) => setCompleteForm({ ...completeForm, blood_group: e.target.value })}
                                className="w-full border border-emerald-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
                              >
                                {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map((bg) => (
                                  <option key={bg} value={bg}>{bg}</option>
                                ))}
                              </select>
                            </div>
                            <div>
                              <label className="block text-[11px] font-semibold text-emerald-950 mb-1">Units *</label>
                              <input
                                type="number"
                                min={1}
                                max={5}
                                required
                                value={completeForm.units_donated}
                                onChange={(e) => setCompleteForm({ ...completeForm, units_donated: e.target.value })}
                                className="w-full border border-emerald-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
                              />
                            </div>
                            <div>
                              <label className="block text-[11px] font-semibold text-emerald-950 mb-1">Donation Date *</label>
                              <input
                                type="date"
                                required
                                max={new Date().toISOString().split('T')[0]}
                                value={completeForm.donation_date}
                                onChange={(e) => setCompleteForm({ ...completeForm, donation_date: e.target.value })}
                                className="w-full border border-emerald-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
                              />
                            </div>
                            <div className="sm:col-span-4 flex items-center gap-2">
                              <Button type="submit" size="sm" disabled={busyApptId === a.id}>
                                {busyApptId === a.id ? 'Verifying & Issuing Cert...' : 'Verify Donation & Issue Certificate'}
                              </Button>
                              <Button type="button" size="sm" variant="outline" onClick={() => setCompleteApptId(null)}>
                                Cancel
                              </Button>
                            </div>
                          </form>
                        )}
                      </Card>
                    ))}
                  </div>
                )}
              </div>
            );
          })()}

          {section === 'reports' && reports && (
            <div className="space-y-4">
              <Card className="p-5">
                <h2 className="font-bold text-surface-900 mb-3">Stock Summary by Blood Group</h2>
                {Object.keys(reports.stock_by_group || {}).length === 0 ? <p className="text-sm text-surface-500">No inventory batches recorded yet.</p> : (
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    {Object.entries(reports.stock_by_group).map(([bg, stats]) => (
                      <div key={bg} className="p-3 rounded-lg border border-surface-200 bg-surface-50 text-xs">
                        <p className="font-bold text-surface-900 text-sm">{bg}</p>
                        <p>Usable: {stats.usable}</p>
                        <p>Reserved: {stats.reserved}</p>
                        <p>Issued: {stats.issued}</p>
                        <p>Held (Unscreened): {stats.unscreened}</p>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
              <Card className="p-5">
                <h2 className="font-bold text-surface-900 mb-2">Verified Donations &amp; Reservations</h2>
                <p className="text-sm text-surface-600">Total Verified Donations: <span className="font-bold text-surface-900">{reports.verified_donations}</span></p>
              </Card>
            </div>
          )}

          {section === 'appeals' && (
            <Card className="p-5 space-y-4">
              <form onSubmit={submitAppeal} className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                <select value={appealForm.blood_group} onChange={(e) => setAppealForm({ ...appealForm, blood_group: e.target.value })} className="border border-surface-300 rounded-lg px-3 py-2 text-sm">
                  {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map((bg) => <option key={bg} value={bg}>{bg}</option>)}
                </select>
                <input type="number" min="1" value={appealForm.units_needed} onChange={(e) => setAppealForm({ ...appealForm, units_needed: e.target.value })} className="border border-surface-300 rounded-lg px-3 py-2 text-sm" />
                <input placeholder="Optional note" value={appealForm.message} onChange={(e) => setAppealForm({ ...appealForm, message: e.target.value })} className="border border-surface-300 rounded-lg px-3 py-2 text-sm" />
                <Button type="submit" size="sm">Publish Appeal</Button>
              </form>
              <div className="space-y-2">
                {appeals.length === 0 ? (
                  <p className="text-sm text-surface-500 border-t border-surface-100 pt-3">No low-stock appeals published yet.</p>
                ) : appeals.map((a) => (
                  <div key={a.id} className="text-xs text-surface-600 border-t border-surface-100 pt-2">
                    <span className="font-semibold text-surface-900">{a.blood_group}</span> • {a.units_needed} unit(s) • {a.city} • Status: {a.status}
                  </div>
                ))}
              </div>
            </Card>
          )}

          {section === 'staff' && (
            <Card className="p-5 space-y-4">
              <form onSubmit={addStaff} className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                <input placeholder="Staff full name" value={staffForm.full_name} onChange={(e) => setStaffForm({ ...staffForm, full_name: e.target.value })} required className="border border-surface-300 rounded-lg px-3 py-2 text-sm" />
                <input type="email" placeholder="Staff email" value={staffForm.email} onChange={(e) => setStaffForm({ ...staffForm, email: e.target.value })} required className="border border-surface-300 rounded-lg px-3 py-2 text-sm" />
                <input type="password" placeholder="Password" value={staffForm.password} onChange={(e) => setStaffForm({ ...staffForm, password: e.target.value })} required className="border border-surface-300 rounded-lg px-3 py-2 text-sm" />
                <select value={staffForm.staff_role} onChange={(e) => setStaffForm({ ...staffForm, staff_role: e.target.value })} className="border border-surface-300 rounded-lg px-3 py-2 text-sm">
                  <option value="verification_officer">Verification Officer</option>
                  <option value="inventory_manager">Inventory Manager</option>
                  <option value="centre_admin">Centre Admin</option>
                </select>
                <div className="sm:col-span-4"><Button type="submit" size="sm">Add Authorized Staff</Button></div>
              </form>
              <div className="space-y-2 text-xs text-surface-600">
                {staffList.length === 0 ? (
                  <p className="text-sm text-surface-500 border-t border-surface-100 pt-3">No staff accounts found.</p>
                ) : staffList.map((s) => (
                  <div key={s.id} className="border-t border-surface-100 pt-2 flex flex-wrap justify-between items-center gap-2">
                    <span>
                      <span className="font-semibold text-surface-900">{s.full_name}</span> ({s.email}) •{' '}
                      <Badge color={s.is_active ? 'success' : 'error'}>{s.is_active ? 'Active' : 'Inactive'}</Badge>
                    </span>
                    <div className="flex items-center gap-2">
                      <span>{s.staff_role.replace(/_/g, ' ')}</span>
                      <Button size="sm" variant="outline" onClick={() => toggleStaffActive(s)}>
                        {s.is_active ? 'Deactivate' : 'Activate'}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {section === 'settings' && (
            <Card className="p-5 space-y-4">
              {centreMeta && (
                <div className="text-xs text-surface-600 bg-surface-50 p-3 rounded-lg border border-surface-200">
                  <span className="font-semibold text-surface-900">Licence Number:</span> {centreMeta.licence_number} • <span className="font-semibold">Status:</span> {centreMeta.status.toUpperCase()}
                </div>
              )}
              <form onSubmit={saveSettings} className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-surface-700 mb-1">Contact Phone</label>
                  <input value={settingsForm.contact_phone} onChange={(e) => setSettingsForm({ ...settingsForm, contact_phone: e.target.value })} required className="w-full border border-surface-300 rounded-lg px-3 py-2 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-surface-700 mb-1">City</label>
                  <input value={settingsForm.city} onChange={(e) => setSettingsForm({ ...settingsForm, city: e.target.value })} required className="w-full border border-surface-300 rounded-lg px-3 py-2 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-surface-700 mb-1">Address</label>
                  <input value={settingsForm.address} onChange={(e) => setSettingsForm({ ...settingsForm, address: e.target.value })} required className="w-full border border-surface-300 rounded-lg px-3 py-2 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-surface-700 mb-1">State</label>
                  <input value={settingsForm.state} onChange={(e) => setSettingsForm({ ...settingsForm, state: e.target.value })} className="w-full border border-surface-300 rounded-lg px-3 py-2 text-sm" />
                </div>
                <div className="sm:col-span-2">
                  <Button type="submit" size="sm">Save Centre Settings</Button>
                </div>
              </form>
            </Card>
          )}
        </>
      )}

      {selectedCertDonationId && (
        <DonationCertificateModal
          donationId={selectedCertDonationId}
          isOpen={Boolean(selectedCertDonationId)}
          onClose={() => setSelectedCertDonationId(null)}
        />
      )}
    </div>
  );
}
