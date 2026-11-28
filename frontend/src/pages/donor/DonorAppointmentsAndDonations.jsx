import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Droplets, Calendar, MapPin, Activity, Award, Printer, QrCode, Clock, PlusCircle,
} from 'lucide-react';
import bloodCentreService from '../../services/bloodCentreService';
import donationService from '../../services/donationService';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import StatusBadge from '../../components/ui/StatusBadge';
import Alert from '../../components/ui/Alert';
import Spinner from '../../components/ui/Spinner';
import EmptyState from '../../components/ui/EmptyState';
import DonationCertificateModal from '../../components/donor/DonationCertificateModal';

export default function DonorAppointmentsAndDonations({ defaultTab = 'pending' }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = searchParams.get('tab') || defaultTab;
  const [activeTab, setActiveTab] = useState(initialTab);

  const [centres, setCentres] = useState([]);
  const [appeals, setAppeals] = useState([]);
  const [appointments, setAppointments] = useState([]);
  const [donations, setDonations] = useState([]);
  const [form, setForm] = useState({ centre_id: '', scheduled_at: '', notes: '' });
  const [loading, setLoading] = useState(true);
  const [booking, setBooking] = useState(false);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [selectedDonationId, setSelectedDonationId] = useState(null);
  const [qrBusyId, setQrBusyId] = useState(null);

  useEffect(() => {
    const paramTab = searchParams.get('tab');
    if (paramTab && ['pending', 'upcoming', 'history'].includes(paramTab)) {
      setActiveTab(paramTab);
    } else {
      setActiveTab(defaultTab);
    }
  }, [defaultTab, searchParams]);

  const loadAll = async () => {
    setLoading(true);
    setErr('');
    try {
      const [cRes, aRes, apRes, dRes] = await Promise.all([
        bloodCentreService.getApprovedCentres().catch(() => ({ data: [] })),
        bloodCentreService.getOpenAppeals().catch(() => ({ data: [] })),
        bloodCentreService.getMyAppointments().catch(() => ({ data: [] })),
        donationService.getMyDonations().catch(() => ({ data: [] })),
      ]);
      setCentres(cRes.data || []);
      setAppeals(aRes.data || []);
      setAppointments(apRes.data || []);
      setDonations(dRes.data || []);
    } catch (e) {
      setErr(e.response?.data?.detail || 'Failed to load appointments and donations.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleTabChange = (tab) => {
    setActiveTab(tab);
    setSearchParams({ tab }, { replace: true });
  };

  const handleBookAppointment = async (e) => {
    e.preventDefault();
    if (booking) return;
    setErr('');
    setMsg('');
    setBooking(true);
    try {
      await bloodCentreService.bookAppointment({ ...form, centre_id: Number(form.centre_id) });
      setMsg('Blood centre appointment booked.');
      setForm({ centre_id: '', scheduled_at: '', notes: '' });
      loadAll();
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to book appointment.');
    } finally {
      setBooking(false);
    }
  };

  const handleOpenQrVerification = async (donationId) => {
    if (qrBusyId === donationId) return;
    setQrBusyId(donationId);
    setErr('');
    try {
      const res = await donationService.getCertificate(donationId);
      const certId = res.data?.certificate_id;
      if (certId) {
        window.open(`/verify-certificate/${encodeURIComponent(certId)}`, '_blank', 'noopener,noreferrer');
      }
    } catch (e2) {
      setErr(e2.response?.data?.detail || 'Failed to open QR verification page.');
    } finally {
      setQrBusyId(null);
    }
  };

  const pendingAppts = appointments.filter((a) => a.status === 'scheduled');
  const upcomingAppts = appointments.filter((a) => a.status === 'accepted');
  const closedAppts = appointments.filter((a) => ['cancelled', 'rejected', 'no_show'].includes(a.status));

  if (loading) return <div className="flex justify-center py-12"><Spinner /></div>;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-surface-900">Appointments &amp; Donations</h1>
        <p className="text-sm text-surface-500">
          Book blood centre appointments, track accepted upcoming donations, and view your verified donation certificates.
        </p>
      </div>

      {msg && <Alert type="success" message={msg} />}
      {err && <Alert type="error" message={err} />}

      {/* Unified Lifecycle Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-surface-200 pb-3">
        {[
          { key: 'pending', label: `Pending Appointments (${pendingAppts.length})` },
          { key: 'upcoming', label: `Upcoming Donations (${upcomingAppts.length})` },
          { key: 'history', label: `Donation History (${donations.length})` },
        ].map((tab) => (
          <button
            key={tab.key}
            type="button"
            onClick={() => handleTabChange(tab.key)}
            className={`px-4 py-2 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
              activeTab === tab.key
                ? 'bg-primary-600 text-white'
                : 'bg-surface-100 text-surface-700 hover:bg-surface-200'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* TAB 1: Pending Appointments + Booking + Appeals */}
      {activeTab === 'pending' && (
        <div className="space-y-6">
          {appeals.length > 0 && (
            <Card className="p-5 space-y-2">
              <h2 className="text-base font-bold text-surface-900 flex items-center gap-2">
                <PlusCircle className="w-4 h-4 text-amber-600" /> Open Low-Stock Appeals
              </h2>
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
            <form onSubmit={handleBookAppointment} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
              <select
                value={form.centre_id}
                onChange={(e) => setForm({ ...form, centre_id: e.target.value })}
                className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm"
                required
              >
                <option value="">Select Blood Centre</option>
                {centres.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.city})</option>)}
              </select>
              <input
                type="datetime-local"
                value={form.scheduled_at}
                onChange={(e) => setForm({ ...form, scheduled_at: e.target.value })}
                className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm"
                required
              />
              <input
                type="text"
                placeholder="Optional notes"
                value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
                className="border border-surface-300 rounded-lg px-2.5 py-2 text-sm"
              />
              <Button type="submit" size="sm" disabled={booking}>
                {booking ? 'Booking...' : 'Book Appointment'}
              </Button>
            </form>
          </Card>

          <Card className="p-5 space-y-3">
            <h2 className="text-base font-bold text-surface-900">Pending Appointments ({pendingAppts.length})</h2>
            {pendingAppts.length === 0 ? (
              <p className="text-sm text-surface-500">No pending appointments awaiting blood centre confirmation.</p>
            ) : (
              <div className="space-y-2">
                {pendingAppts.map((a) => (
                  <div key={a.id} className="text-xs border border-surface-200 rounded-lg p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 bg-surface-50">
                    <div>
                      <p className="font-semibold text-surface-900">{a.centre_name} ({a.centre_city})</p>
                      <p className="text-surface-600 mt-0.5 flex items-center gap-1.5">
                        <Clock className="w-3.5 h-3.5 text-surface-400" />
                        {new Date(a.scheduled_at).toLocaleString('en-IN')} {a.notes ? `• ${a.notes}` : ''}
                      </p>
                    </div>
                    <Badge color="warning">PENDING</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {closedAppts.length > 0 && (
            <Card className="p-5 space-y-2">
              <h2 className="text-sm font-bold text-surface-700">Cancelled / Declined Appointments ({closedAppts.length})</h2>
              {closedAppts.map((a) => (
                <div key={a.id} className="text-xs border-b border-surface-100 py-2 flex justify-between items-center">
                  <span>{a.centre_name} ({a.centre_city}) • {new Date(a.scheduled_at).toLocaleString('en-IN')}</span>
                  <Badge color="error">{a.status.toUpperCase()}</Badge>
                </div>
              ))}
            </Card>
          )}
        </div>
      )}

      {/* TAB 2: Upcoming Donations (Accepted Appointments) */}
      {activeTab === 'upcoming' && (
        <div className="space-y-3">
          {upcomingAppts.length === 0 ? (
            <EmptyState
              icon={Calendar}
              title="No upcoming donations"
              description="Once a blood centre accepts your appointment, it will appear here until your donation is completed and verified."
            />
          ) : (
            upcomingAppts.map((a) => (
              <Card key={a.id} className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-bold text-surface-900">Appointment #{a.id} • {a.centre_name}</span>
                    <Badge color="success">ACCEPTED — UPCOMING DONATION</Badge>
                  </div>
                  <p className="text-xs text-surface-600 mt-1 flex items-center gap-1.5">
                    <Calendar className="w-3.5 h-3.5 text-surface-400" />
                    Scheduled: {new Date(a.scheduled_at).toLocaleString('en-IN')} • {a.centre_city}
                    {a.notes ? ` • ${a.notes}` : ''}
                  </p>
                </div>
              </Card>
            ))
          )}
        </div>
      )}

      {/* TAB 3: Donation History & Certificates */}
      {activeTab === 'history' && (
        donations.length === 0 ? (
          <EmptyState
            icon={Droplets}
            title="No donations yet"
            description="Your completed and verified donations will appear here with downloadable certificates and QR verification."
          />
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {donations.map((donation) => (
              <Card key={donation.id} className="p-6">
                <div className="flex justify-between items-start mb-4">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-full bg-red-100 flex items-center justify-center">
                      <Droplets className="w-5 h-5 text-red-500" />
                    </div>
                    <div>
                      <h3 className="font-bold text-surface-900">{donation.blood_group}</h3>
                      <p className="text-sm text-surface-500">{donation.units_donated} Unit(s)</p>
                    </div>
                  </div>
                  <StatusBadge status={donation.status} />
                </div>

                <div className="space-y-2 text-sm text-surface-600 mt-4 pt-4 border-t border-surface-200">
                  <div className="flex items-center gap-2">
                    <Calendar className="w-4 h-4 text-surface-400" />
                    <span>{new Date(donation.donation_date).toLocaleDateString()}</span>
                  </div>
                  {donation.hospital_name && (
                    <div className="flex items-center gap-2">
                      <MapPin className="w-4 h-4 text-surface-400" />
                      <span>{donation.hospital_name}</span>
                    </div>
                  )}
                  {donation.request_id && (
                    <div className="flex items-center gap-2 mt-2 pt-2 border-t border-surface-100">
                      <Activity className="w-4 h-4 text-surface-400" />
                      <span className="text-xs font-medium uppercase tracking-wider text-primary-600">
                        Request FULFILLED
                      </span>
                    </div>
                  )}

                  {donation.status === 'verified' && (
                    <div className="mt-3 pt-3 border-t border-surface-100 flex flex-wrap items-center gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        icon={Award}
                        onClick={() => setSelectedDonationId(donation.id)}
                      >
                        View Certificate
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        icon={Printer}
                        onClick={() => setSelectedDonationId(donation.id)}
                      >
                        Download Certificate
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        icon={QrCode}
                        disabled={qrBusyId === donation.id}
                        onClick={() => handleOpenQrVerification(donation.id)}
                      >
                        {qrBusyId === donation.id ? 'Opening...' : 'QR Verification'}
                      </Button>
                    </div>
                  )}
                </div>
              </Card>
            ))}
          </div>
        )
      )}

      <DonationCertificateModal
        donationId={selectedDonationId}
        isOpen={!!selectedDonationId}
        onClose={() => setSelectedDonationId(null)}
      />
    </div>
  );
}
