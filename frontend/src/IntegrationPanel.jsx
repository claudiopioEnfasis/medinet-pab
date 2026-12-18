import React, { useState } from 'react';
import { request } from './api.js';

const labels = { connected: 'Conectado', unavailable: 'No disponible', disabled: 'Deshabilitado' };
export default function IntegrationPanel() {
  const [status, setStatus] = useState(null);
  const [events, setEvents] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function refresh(retry = false) {
    setBusy(true); setError(''); setStatus(null); setEvents(null);
    try {
      if (retry) await request('/integrations/events/retry', { method: 'POST' });
      const [connections, audit] = await Promise.all([request('/integrations/status'), request('/integrations/events')]);
      setStatus(connections); setEvents(audit);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  return <details className="integration-panel" onToggle={event => { if (event.currentTarget.open) refresh(); }}>
    <summary>Diagnóstico técnico de integraciones · Administrador</summary>
    <div className="integration-body">
      <p>Contratos de demostración EVA 4. Los servicios etiquetados MOCK utilizan exclusivamente datos ficticios.</p>
      <div className="integration-actions"><button className="button secondary tiny" type="button" disabled={busy} onClick={() => refresh()}>Comprobar conexiones</button>
        {status?.mode === 'mock' && <button className="button secondary tiny" type="button" disabled={busy} onClick={() => refresh(true)}>Reintentar auditoría pendiente</button>}</div>
      {busy && <p role="status">Comprobando conexiones reales…</p>}
      {error && <p role="alert">{error}</p>}
      {status && <><p>Modo: <strong>{status.mode}</strong> · Comprobado: {new Date(status.checked_at).toLocaleString('es-CL')}</p>
        <ul className="integration-services">{Object.entries(status.services).map(([name, service]) => <li key={name}><strong>{name}</strong> <span className="integration-tag">{service.label}</span> <span className={service.status === 'connected' ? 'integration-ok' : 'integration-off'}>{labels[service.status]}</span></li>)}</ul></>}
      {events && <>
        <p>AUD: {labels[events.aud_status]} · Recibidos por AUD en esta consulta: <strong>{events.received_by_aud.length}</strong>. Los pendientes locales no se contabilizan como recibidos.</p>
        <div className="integration-events"><table><caption>Registro local y estado de entrega</caption><thead><tr><th>UTC</th><th>Evento</th><th>Recurso</th><th>Usuario</th><th>Entrega</th><th>Correlación</th></tr></thead>
          <tbody>{events.local.map(event => <tr key={event.event_id}><td>{event.timestamp}</td><td>{event.event_type}</td><td>{event.resource_id}</td><td>{event.user}</td><td>{event.delivery} ({event.attempts}){event.last_error && <small>{event.last_error}</small>}</td><td>{event.correlation_id}</td></tr>)}</tbody></table></div>
        <div className="integration-events"><table><caption>Acuses comprobados: eventos almacenados por AUD</caption><thead><tr><th>ID de evento</th><th>Tipo</th><th>Correlación</th></tr></thead><tbody>{events.received_by_aud.map(event => <tr key={event.event_id}><td>{event.event_id}</td><td>{event.event_type}</td><td>{event.correlation_id}</td></tr>)}</tbody></table></div>
      </>}
    </div>
  </details>;
}
