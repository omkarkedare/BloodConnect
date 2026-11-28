import { useEffect, useState } from 'react';
import {
  BarChart3, Droplets, ClipboardList, Award, Activity,
  RotateCw, Printer, Calendar, PlusCircle, FileText,
} from 'lucide-react';
import bloodCentreService from '../../services/bloodCentreService';
import Card from '../../components/ui/Card';
import StatCard from '../../components/ui/StatCard';
import Button from '../../components/ui/Button';
import Alert from '../../components/ui/Alert';
import Spinner from '../../components/ui/Spinner';
import Badge from '../../components/ui/Badge';

const BLOOD_GROUPS = ['O+', 'A+', 'B+', 'AB+', 'O-', 'A-', 'B-', 'AB-'];

export default function CentreReports() {
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [timeframe, setTimeframe] = useState('all');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');

  const loadReports = async (isRefresh = false, overrides = {}) => {
    if (isRefresh) setRefreshing(true);
    else setLoading(true);
    setError('');

    const tf = overrides.timeframe ?? timeframe;
    const sd = overrides.startDate ?? startDate;
    const ed = overrides.endDate ?? endDate;

    const params = { timeframe: tf };
    if (sd) params.start_date = sd;
    if (ed) params.end_date = ed;

    try {
      const res = await bloodCentreService.getReports(params);
      setReport(res.data);
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to load blood centre operational reports.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadReports();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleTimeframeChange = (nextTf) => {
    setTimeframe(nextTf);
    if (nextTf !== 'custom') {
      setStartDate('');
      setEndDate('');
      loadReports(true, { timeframe: nextTf, startDate: '', endDate: '' });
    }
  };

  const handleApplyCustomDates = (e) => {
    e.preventDefault();
    setTimeframe('custom');
    loadReports(true, { timeframe: 'custom', startDate, endDate });
  };

  if (loading) return <div className="flex justify-center py-12"><Spinner /></div>;
  if (error) {
    return (
      <div className="space-y-4">
        <Alert type="error" message={error} />
        <Button size="sm" variant="outline" onClick={() => loadReports()}>Retry</Button>
      </div>
    );
  }

  const summary = report?.summary || {};
  const stockByGroup = report?.stock_by_group || {};
  const reservationCounts = report?.reservation_counts || {};
  const urgencyCounts = report?.requests_by_urgency || {};
  const monthlyActivity = report?.monthly_activity || [];

  const maxStockVal = Math.max(
    1,
    ...BLOOD_GROUPS.map((bg) => {
      const g = stockByGroup[bg];
      return g ? (g.usable || 0) + (g.reserved || 0) + (g.issued || 0) + (g.unscreened || 0) : 0;
    })
  );

  const totalReservations = Object.values(reservationCounts).reduce((a, b) => a + b, 0);
  const totalUrgencyReqs = Object.values(urgencyCounts).reduce((a, b) => a + b, 0);
  const maxMonthlyVal = Math.max(
    1,
    ...monthlyActivity.map((m) => Math.max(m.donations || 0, m.reservations || 0, m.issued_units || 0))
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-surface-900">Centre Operational Reports</h1>
          <p className="text-sm text-surface-500">
            Authorized analytics for {report?.centre_name || 'your blood centre'} — real-time inventory, utilization, requests, reservations, and certificates.
          </p>
        </div>
        <div className="flex items-center gap-2 print:hidden">
          <Button size="sm" variant="outline" onClick={() => loadReports(true)} disabled={refreshing}>
            <RotateCw className={`w-4 h-4 mr-1.5 ${refreshing ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
          <Button size="sm" variant="outline" onClick={() => window.print()}>
            <Printer className="w-4 h-4 mr-1.5" />
            Print
          </Button>
        </div>
      </div>

      {/* Timeframe & Date Filter Bar */}
      <Card className="p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4 print:hidden">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-surface-500 mr-1 flex items-center gap-1">
            <Calendar className="w-3.5 h-3.5" /> Period:
          </span>
          {[
            { key: 'all', label: 'All Time' },
            { key: '30d', label: 'Last 30 Days' },
            { key: '90d', label: 'Last 90 Days' },
            { key: 'year', label: 'Last 12 Months' },
          ].map((opt) => (
            <button
              key={opt.key}
              type="button"
              onClick={() => handleTimeframeChange(opt.key)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                timeframe === opt.key
                  ? 'bg-primary-600 text-white'
                  : 'bg-surface-100 text-surface-700 hover:bg-surface-200'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <form onSubmit={handleApplyCustomDates} className="flex flex-wrap items-center gap-2">
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            aria-label="Start date"
            className="border border-surface-300 rounded-lg px-2.5 py-1.5 text-xs"
          />
          <span className="text-xs text-surface-400">to</span>
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            aria-label="End date"
            className="border border-surface-300 rounded-lg px-2.5 py-1.5 text-xs"
          />
          <Button type="submit" size="sm" variant="outline">Apply</Button>
        </form>
      </Card>

      {/* KPI Summary Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Usable Stock Units"
          value={summary.usable_units ?? 0}
          icon={Droplets}
          color="success"
          trend={`${summary.total_batches ?? 0} batch(es) in period`}
          to="/blood-centre/inventory"
        />
        <StatCard
          label="Stock Utilization Rate"
          value={`${summary.utilization_rate_pct ?? 0}%`}
          icon={BarChart3}
          color="primary"
          trend={`${summary.issued_units ?? 0} issued • ${summary.reserved_units ?? 0} reserved`}
          to="/blood-centre/inventory"
        />
        <StatCard
          label="Active vs Completed Reservations"
          value={`${summary.active_reservations ?? 0} / ${summary.completed_reservations ?? summary.fulfilled_reservations ?? 0}`}
          icon={ClipboardList}
          color="secondary"
          trend={`Partial: ${summary.partial_issues_count ?? 0} • Cancelled: ${summary.cancelled_reservations ?? 0} • Expired: ${summary.expired_reservations ?? 0}`}
          to="/blood-centre/reservations"
        />
        <StatCard
          label="Donations & Certificates"
          value={summary.certificates_issued ?? report?.verified_donations ?? 0}
          icon={Award}
          color="success"
          trend={`${summary.pending_donations ?? 0} pending verification`}
          to="/blood-centre/certificates"
        />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard
          label="Matching Requests"
          value={summary.matching_requests_count ?? 0}
          icon={FileText}
          color="amber"
          trend={`${summary.open_matching_requests ?? 0} currently open`}
          to="/blood-centre/requests"
        />
        <StatCard
          label="Donor Appointments"
          value={summary.appointments_total ?? 0}
          icon={Activity}
          color="purple"
          trend="Scheduled & completed visits"
          to="/blood-centre/appointments"
        />
        <StatCard
          label="Open Low-Stock Appeals"
          value={summary.open_appeals ?? 0}
          icon={PlusCircle}
          color="rose"
          trend={`${summary.near_expiry_batches ?? 0} near-expiry batch(es)`}
          to="/blood-centre/appeals"
        />
      </div>

      {/* Stock & Utilization Chart by Blood Group */}
      <Card className="p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-5">
          <div>
            <h2 className="text-base font-bold text-surface-900">Blood Group Stock &amp; Utilization Breakdown</h2>
            <p className="text-xs text-surface-500">Usable screened units vs reserved, issued, and unscreened held stock</p>
          </div>
          <div className="flex flex-wrap gap-3 text-xs">
            <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-emerald-500 inline-block" /> Usable</span>
            <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-blue-500 inline-block" /> Reserved</span>
            <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-primary-600 inline-block" /> Issued</span>
            <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-amber-400 inline-block" /> Held</span>
          </div>
        </div>

        {Object.keys(stockByGroup).length === 0 ? (
          <p className="text-sm text-surface-500 py-6 text-center">No inventory batches recorded in the selected period.</p>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-4 items-end pt-2">
            {BLOOD_GROUPS.map((bg) => {
              const g = stockByGroup[bg] || { usable: 0, reserved: 0, issued: 0, unscreened: 0 };
              const total = g.usable + g.reserved + g.issued + g.unscreened;
              return (
                <div key={bg} className="flex flex-col items-center gap-2">
                  <div className="w-full h-36 bg-surface-50 rounded-lg border border-surface-100 p-2 flex items-end justify-center gap-1">
                    <div
                      className="w-3 bg-emerald-500 rounded-t transition-all"
                      style={{ height: `${Math.max(g.usable > 0 ? 8 : 0, Math.round((g.usable / maxStockVal) * 100))}%` }}
                      title={`Usable: ${g.usable}`}
                    />
                    <div
                      className="w-3 bg-blue-500 rounded-t transition-all"
                      style={{ height: `${Math.max(g.reserved > 0 ? 8 : 0, Math.round((g.reserved / maxStockVal) * 100))}%` }}
                      title={`Reserved: ${g.reserved}`}
                    />
                    <div
                      className="w-3 bg-primary-600 rounded-t transition-all"
                      style={{ height: `${Math.max(g.issued > 0 ? 8 : 0, Math.round((g.issued / maxStockVal) * 100))}%` }}
                      title={`Issued: ${g.issued}`}
                    />
                    <div
                      className="w-3 bg-amber-400 rounded-t transition-all"
                      style={{ height: `${Math.max(g.unscreened > 0 ? 8 : 0, Math.round((g.unscreened / maxStockVal) * 100))}%` }}
                      title={`Held: ${g.unscreened}`}
                    />
                  </div>
                  <div className="text-center">
                    <p className="font-bold text-sm text-surface-900">{bg}</p>
                    <p className="text-[11px] text-surface-500">{total} units</p>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      {/* Reservation Outcomes & Request Urgency */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="p-6">
          <h2 className="text-base font-bold text-surface-900 mb-4">Reservation Outcomes</h2>
          {totalReservations === 0 ? (
            <p className="text-sm text-surface-500 py-4">No stock reservations in the selected period.</p>
          ) : (
            <div className="space-y-3">
              {Object.entries(reservationCounts).map(([statusKey, count]) => {
                const pct = Math.round((count / totalReservations) * 100);
                return (
                  <div key={statusKey} className="space-y-1">
                    <div className="flex justify-between text-xs font-medium">
                      <span className="capitalize text-surface-700">{statusKey.replace(/_/g, ' ')}</span>
                      <span className="text-surface-900 font-semibold">{count} ({pct}%)</span>
                    </div>
                    <div className="w-full h-2.5 bg-surface-100 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full ${
                          statusKey === 'issued' ? 'bg-emerald-500'
                            : statusKey === 'reserved' || statusKey === 'partially_issued' ? 'bg-blue-500'
                            : statusKey === 'pending_centre' ? 'bg-amber-400'
                            : 'bg-surface-400'
                        }`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Card>

        <Card className="p-6">
          <h2 className="text-base font-bold text-surface-900 mb-4">Matching Requests by Urgency</h2>
          {totalUrgencyReqs === 0 ? (
            <p className="text-sm text-surface-500 py-4">No matching blood requests in the selected period.</p>
          ) : (
            <div className="space-y-3">
              {['critical', 'urgent', 'normal'].map((urg) => {
                const count = urgencyCounts[urg] || 0;
                const pct = Math.round((count / totalUrgencyReqs) * 100);
                return (
                  <div key={urg} className="space-y-1">
                    <div className="flex justify-between text-xs font-medium">
                      <span className="uppercase text-surface-700">{urg}</span>
                      <span className="text-surface-900 font-semibold">{count} ({pct}%)</span>
                    </div>
                    <div className="w-full h-2.5 bg-surface-100 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full ${
                          urg === 'critical' ? 'bg-red-500' : urg === 'urgent' ? 'bg-amber-500' : 'bg-blue-500'
                        }`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Card>
      </div>

      {/* Monthly Activity Trend */}
      <Card className="p-6">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h2 className="text-base font-bold text-surface-900">Monthly Activity Trend</h2>
            <p className="text-xs text-surface-500">Verified donations, reservations, and issued units by month</p>
          </div>
          <Badge color="info">{monthlyActivity.length} month(s)</Badge>
        </div>
        {monthlyActivity.length === 0 ? (
          <p className="text-sm text-surface-500 py-4">No monthly activity recorded yet.</p>
        ) : (
          <div className="space-y-3">
            {monthlyActivity.map((m) => (
              <div key={m.month} className="grid grid-cols-12 items-center gap-3 text-xs">
                <span className="col-span-2 font-mono font-semibold text-surface-700">{m.month}</span>
                <div className="col-span-7 space-y-1">
                  <div className="flex items-center gap-2">
                    <div className="h-2 bg-emerald-500 rounded-full" style={{ width: `${Math.round(((m.donations || 0) / maxMonthlyVal) * 100)}%` }} />
                    <span className="text-surface-600">{m.donations} donations</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="h-2 bg-primary-600 rounded-full" style={{ width: `${Math.round(((m.issued_units || 0) / maxMonthlyVal) * 100)}%` }} />
                    <span className="text-surface-600">{m.issued_units} issued units</span>
                  </div>
                </div>
                <span className="col-span-3 text-right text-surface-600">{m.reservations} reservation(s)</span>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
