function(ctx)
  if std.length(ctx.identity.verifiable_addresses) > 0
     && std.length([a for a in ctx.identity.verifiable_addresses if !a.verified]) == 0
  then error 'cancel'
  else { token: '' }
