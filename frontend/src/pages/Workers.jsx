import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import DashboardLayout from "../layouts/DashboardLayout";
import "../styles/workers.css";

import {
  FaUsers,
  FaUserCheck,
  FaUserClock,
  FaUserCog,
  FaPhone,
  FaMapMarkerAlt,
  FaTools,
  FaSearch,
  FaClipboardCheck,
  FaFilter,
  FaTasks,
  FaPlus,
  FaEdit,
  FaTrash,
} from "react-icons/fa";

const STATUSES = ["Available", "Assigned", "Busy"];
const EMPTY_FORM = { name: "", phone: "", area: "", road: "", task: "", status: "Available" };

export default function Workers() {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("All");

  const [workers, setWorkers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [formOpen, setFormOpen] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);

  const apiError = (err, fallback) =>
    err.response?.data?.error || err.response?.data?.message || fallback;

  const loadWorkers = useCallback(async () => {
    try {
      const { data } = await axios.get("/api/workers/");
      setWorkers(Array.isArray(data) ? data : []);
      setError("");
    } catch (err) {
      setError(apiError(err, "Could not load workers from the server."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadWorkers();
  }, [loadWorkers]);

  /* =========================
     STATUS UPDATE (saved in database)
  ========================= */

  const updateStatus = async (id, newStatus) => {
    const previous = workers;
    setWorkers((current) =>
      current.map((worker) =>
        worker.id === id ? { ...worker, status: newStatus } : worker
      )
    );
    try {
      await axios.put(`/api/workers/${id}/status`, { status: newStatus });
    } catch (err) {
      setWorkers(previous);
      setError(apiError(err, "Could not update the worker status."));
    }
  };

  /* =========================
     ADD / EDIT / DELETE
  ========================= */

  const openAdd = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setFormOpen(true);
  };

  const openEdit = (worker) => {
    setEditingId(worker.id);
    setForm({
      name: worker.name || "",
      phone: worker.phone || "",
      area: worker.area || "",
      road: worker.road || "",
      task: worker.task || "",
      status: worker.status || "Available",
    });
    setFormOpen(true);
  };

  const saveWorker = async (event) => {
    event.preventDefault();
    setSaving(true);
    try {
      if (editingId) {
        await axios.put(`/api/workers/${editingId}`, form);
      } else {
        await axios.post("/api/workers/", form);
      }
      setFormOpen(false);
      await loadWorkers();
    } catch (err) {
      setError(apiError(err, "Could not save the worker."));
    } finally {
      setSaving(false);
    }
  };

  const removeWorker = async (worker) => {
    if (!window.confirm(`Delete ${worker.name}?`)) return;
    try {
      await axios.delete(`/api/workers/${worker.id}`);
      await loadWorkers();
    } catch (err) {
      setError(apiError(err, "Could not delete the worker."));
    }
  };

  /* =========================
     SEARCH + FILTER
  ========================= */

  const filteredWorkers = workers.filter((worker) => {
    const searchText = `
      ${worker.name || ""}
      ${worker.area || ""}
      ${worker.road || ""}
      ${worker.task || ""}
      ${worker.status || ""}
    `.toLowerCase();

    const matchesSearch = searchText.includes(
      search.toLowerCase()
    );

    const matchesStatus =
      statusFilter === "All" ||
      worker.status === statusFilter;

    return matchesSearch && matchesStatus;
  });

  /* =========================
     STATS
  ========================= */

  const totalWorkers = workers.length;

  const availableWorkers = workers.filter(
    (worker) => worker.status === "Available"
  ).length;

  const assignedWorkers = workers.filter(
    (worker) => worker.status === "Assigned"
  ).length;

  const busyWorkers = workers.filter(
    (worker) => worker.status === "Busy"
  ).length;

  return (
    <DashboardLayout>
      <div className="workers-page">

        {/* ================= HEADER ================= */}

        <div className="workers-header">

          <div>
            <div className="workers-title-row">
              <div className="workers-title-icon">
                <FaUsers />
              </div>

              <div>
                <h1>Workers</h1>

                <p>
                  Manage road maintenance workers and assignments
                </p>
              </div>
            </div>
          </div>

          <div style={{ display: "flex", gap: "12px", alignItems: "center", flexWrap: "wrap" }}>
            <div className="workers-header-badge">
              <FaClipboardCheck />
              <span>Maintenance Team</span>
            </div>
            <button type="button" className="worker-add-btn" onClick={openAdd}>
              <FaPlus /> Add Worker
            </button>
          </div>

        </div>

        {error && (
          <div className="worker-error" role="alert">
            {error}
            <button type="button" onClick={() => setError("")} aria-label="Dismiss">×</button>
          </div>
        )}

        {formOpen && (
          <div className="worker-modal-backdrop" onClick={() => setFormOpen(false)}>
            <form className="worker-modal" onClick={(e) => e.stopPropagation()} onSubmit={saveWorker}>
              <h3>{editingId ? "Edit Worker" : "Add Worker"}</h3>
              {[
                ["name", "Name", true],
                ["phone", "Phone", false],
                ["area", "Area", false],
                ["road", "Assigned road", false],
                ["task", "Task", false],
              ].map(([key, label, required]) => (
                <label key={key}>
                  <span>{label}</span>
                  <input
                    value={form[key]}
                    required={required}
                    maxLength={100}
                    onChange={(e) => setForm({ ...form, [key]: e.target.value })}
                  />
                </label>
              ))}
              <label>
                <span>Status</span>
                <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                  {STATUSES.map((st) => <option key={st}>{st}</option>)}
                </select>
              </label>
              <div className="worker-modal-actions">
                <button type="button" className="secondary" onClick={() => setFormOpen(false)}>Cancel</button>
                <button type="submit" disabled={saving}>{saving ? "Saving…" : "Save"}</button>
              </div>
            </form>
          </div>
        )}

        {/* ================= STATS ================= */}

        <div className="workers-stats">

          <div className="worker-stat blue">
            <div className="worker-stat-icon">
              <FaUsers />
            </div>

            <div>
              <span>Total Workers</span>
              <h2>{totalWorkers}</h2>
            </div>
          </div>

          <div className="worker-stat green">
            <div className="worker-stat-icon">
              <FaUserCheck />
            </div>

            <div>
              <span>Available</span>
              <h2>{availableWorkers}</h2>
            </div>
          </div>

          <div className="worker-stat orange">
            <div className="worker-stat-icon">
              <FaUserClock />
            </div>

            <div>
              <span>Assigned</span>
              <h2>{assignedWorkers}</h2>
            </div>
          </div>

          <div className="worker-stat red">
            <div className="worker-stat-icon">
              <FaUserCog />
            </div>

            <div>
              <span>Busy</span>
              <h2>{busyWorkers}</h2>
            </div>
          </div>

        </div>

        {/* ================= MANAGEMENT CARD ================= */}

        <div className="workers-card">

          <div className="workers-card-header">

            <div>
              <div className="workers-section-title">
                <FaTasks />
                <h2>Worker Management</h2>
              </div>

              <p>
                View, search and manage road maintenance workers
              </p>
            </div>

            <div className="workers-controls">

              {/* SEARCH */}

              <div className="worker-search">

                <FaSearch />

                <input
                  type="text"
                  placeholder="Search workers..."
                  value={search}
                  onChange={(e) =>
                    setSearch(e.target.value)
                  }
                />

              </div>

              {/* STATUS FILTER */}

              <div className="worker-filter">

                <FaFilter />

                <select
                  value={statusFilter}
                  onChange={(e) =>
                    setStatusFilter(e.target.value)
                  }
                >
                  <option value="All">All Status</option>
                  <option value="Available">Available</option>
                  <option value="Assigned">Assigned</option>
                  <option value="Busy">Busy</option>
                </select>

              </div>

            </div>

          </div>

          {/* ================= TABLE ================= */}

          <div className="workers-table-wrapper">

            <table className="workers-table">

              <thead>
                <tr>
                  <th>Worker</th>
                  <th>Contact</th>
                  <th>Area</th>
                  <th>Assigned Road</th>
                  <th>Task</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>

              <tbody>

                {filteredWorkers.length > 0 ? (

                  filteredWorkers.map((worker) => (

                    <tr key={worker.id}>

                      {/* WORKER */}

                      <td>

                        <div className="worker-profile">

                          <div className="worker-avatar">
                            {(worker.name || "?").charAt(0)}
                          </div>

                          <div>
                            <strong>
                              {worker.name}
                            </strong>

                            <small>
                              Worker #{worker.id}
                            </small>
                          </div>

                        </div>

                      </td>

                      {/* PHONE */}

                      <td>

                        <div className="worker-contact">

                          <FaPhone />

                          <span>
                            {worker.phone}
                          </span>

                        </div>

                      </td>

                      {/* AREA */}

                      <td>

                        <div className="worker-area">

                          <FaMapMarkerAlt />

                          <span>
                            {worker.area}
                          </span>

                        </div>

                      </td>

                      {/* ROAD */}

                      <td>

                        <strong className="road-name">
                          {worker.road}
                        </strong>

                      </td>

                      {/* TASK */}

                      <td>

                        <div className="worker-task">

                          <FaTools />

                          <span>
                            {worker.task}
                          </span>

                        </div>

                      </td>

                      {/* STATUS */}

                      <td>

                        <div className="worker-status-wrapper">

                          <span
                            className={`worker-status ${worker.status.toLowerCase()}`}
                          >
                            <span className="status-dot"></span>
                            {worker.status}
                          </span>

                          <select
                            className="status-select"
                            value={worker.status}
                            onChange={(e) =>
                              updateStatus(
                                worker.id,
                                e.target.value
                              )
                            }
                          >
                            <option value="Available">
                              Available
                            </option>

                            <option value="Assigned">
                              Assigned
                            </option>

                            <option value="Busy">
                              Busy
                            </option>
                          </select>

                        </div>

                      </td>

                      {/* ACTIONS */}

                      <td>
                        <div className="worker-actions">
                          <button type="button" title="Edit" onClick={() => openEdit(worker)}><FaEdit /></button>
                          <button type="button" title="Delete" className="danger" onClick={() => removeWorker(worker)}><FaTrash /></button>
                        </div>
                      </td>

                    </tr>

                  ))

                ) : (

                  <tr>

                    <td
                      colSpan="7"
                      className="no-workers"
                    >

                      <FaUsers />

                      <strong>
                        {loading ? "Loading workers…" : "No workers found"}
                      </strong>

                      <span>
                        {loading ? "Fetching from the database." : "Try changing your search or filter, or add a worker."}
                      </span>

                    </td>

                  </tr>

                )}

              </tbody>

            </table>

          </div>

          {/* TABLE FOOTER */}

          <div className="workers-table-footer">

            <span>
              Showing{" "}
              <strong>
                {filteredWorkers.length}
              </strong>{" "}
              of{" "}
              <strong>
                {totalWorkers}
              </strong>{" "}
              workers
            </span>

            <span className="worker-footer-status">
              <span className="status-dot"></span>
              Live team status
            </span>

          </div>

        </div>

        {/* ================= INFO CARDS ================= */}

        <div className="workers-info">

          <div className="workers-info-card">

            <div className="info-icon">
              <FaTools />
            </div>

            <div>
              <strong>
                Road Maintenance
              </strong>

              <span>
                Workers can be assigned to pothole
                repair and road inspection tasks.
              </span>
            </div>

          </div>

          <div className="workers-info-card">

            <div className="info-icon">
              <FaMapMarkerAlt />
            </div>

            <div>
              <strong>
                Area Based Assignment
              </strong>

              <span>
                Assign workers according to road
                location and maintenance requirements.
              </span>
            </div>

          </div>

          <div className="workers-info-card">

            <div className="info-icon">
              <FaUserCheck />
            </div>

            <div>
              <strong>
                Team Availability
              </strong>

              <span>
                Track available, assigned and busy
                workers from one place.
              </span>
            </div>

          </div>

        </div>

      </div>
    </DashboardLayout>
  );
}
