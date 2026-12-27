"""Transparent, separate scenario cost basis; no inferred unit price for non-purchased stock."""
def cost_basis(p,result):
    price={s['buffer']:s['cost_eur'] for s in p['suppliers']}
    rows=[]
    for b in p['buffers']:
        if b['initial']<=0:continue
        unit=price.get(b['id'])
        rows.append({'buffer':b['id'],'initial':b['initial'],'supplier_unit_eur':unit,'opening_value_eur':round(b['initial']*unit,2) if unit is not None else None})
    cost=result['cost']; energy=cost.get('energy_kwh',0)*p['electricity_eur_kwh'];purchase=cost.get('purchase_eur',0);labor=cost.get('labor_eur',0);transport=cost.get('transport_eur',0)
    opening=sum(b['initial']*price[b['id']] for b in p['buffers'] if b['id'] in price)
    unknown=sum(r['initial'] for r in rows if r['opening_value_eur'] is None)
    return {'purchase_commitments_eur':round(purchase,2),'active_labor_eur':round(labor,2),'transport_eur':round(transport,2),'electricity_eur':round(energy,2),'direct_cost_eur':result['summary']['cost_eur'],'supplier_priced_opening_stock_eur':round(opening,2),'opening_unpriced_units':unknown,'including_known_opening_stock_eur':round(purchase+labor+transport+energy+opening,2),'opening_stock':rows,'limits':'Separate scenario comparison basis: supplier policy prices value opening stock only in the same buffer. Other opening stock is unpriced, not free. This is not a financial statement or complete cost of goods sold. Direct cost and simulation policies are unchanged.'}
