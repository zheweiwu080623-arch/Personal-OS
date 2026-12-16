export function unwrapData(envelope) {
  if (!envelope || typeof envelope !== 'object' || envelope.ok !== true || !Object.prototype.hasOwnProperty.call(envelope, 'data')) {
    throw new Error('Workspace response did not contain a successful data envelope');
  }
  return envelope.data;
}

export function idPart(value) {
  return encodeURIComponent(String(value ?? '').trim());
}
