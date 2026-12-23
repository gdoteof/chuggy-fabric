local claims = std.extVar('claims');
local verified =
  std.objectHas(claims, 'email')
  && std.objectHas(claims, 'email_verified')
  && claims.email_verified == true;
if !verified then error 'Google has not verified an address for this account' else {
  identity: {
    traits: { email: claims.email },
    verified_addresses: [{ via: 'email', value: claims.email }],
    metadata_admin: { google_id: claims.sub, google_email: claims.email },
  },
}
