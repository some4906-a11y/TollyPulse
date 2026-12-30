"""Source-attributed Wikidata financial observations, isolated from trade and live totals."""
import json
from typing import Annotated, Literal
from pydantic import Field, StringConstraints, model_validator
from .ingestion import StrictModel, Amount, Conflict
from .models import MAX_BIGINT

QID=Annotated[str,StringConstraints(pattern=r"^Q[1-9][0-9]{0,14}$")]
Property=Literal["P2130","P2142"]
Currency=Literal["INR","USD","EUR","GBP","AUD","CAD","JPY","MYR"]
Market=Literal["unspecified","worldwide","india","united_states","united_kingdom","australia","canada","andhra_pradesh","telangana"]
ClaimId=Annotated[str,StringConstraints(pattern=r"^Q[1-9][0-9]{0,14}\$[0-9a-fA-F-]{36}$")]
Qualifier=Annotated[str,StringConstraints(pattern=r"^P[1-9][0-9]{0,9}$")]
class Claim(StrictModel):
    claim_id: ClaimId
    property: Property
    currency: Currency
    amount_minor: Amount
    lower_minor: Amount | None = None
    upper_minor: Amount | None = None
    market: Market = "unspecified"
    rank: Literal["preferred","normal"]
    reference_count: Annotated[int,Field(strict=True,ge=1,le=1000)]
    qualifier_properties: Annotated[list[Qualifier],Field(max_length=40)] = Field(default_factory=list)
    @model_validator(mode="after")
    def check(self):
        if (self.lower_minor is None)!=(self.upper_minor is None):
            raise ValueError("Both quantity bounds are required")
        if self.lower_minor is not None and not self.lower_minor<=self.amount_minor<=self.upper_minor:
            raise ValueError("Invalid source quantity bounds")
        if self.property=="P2130" and self.market!="unspecified":
            raise ValueError("Production cost market must be unspecified")
        if self.market!="unspecified" and not set(self.qualifier_properties)&{"P276","P1001"}:
            raise ValueError("Market requires explicit geographic qualifier")
        return self

class Snapshot(StrictModel):
    qid: QID
    source_revision: Annotated[int,Field(strict=True,gt=0,le=MAX_BIGINT)]
    claims: Annotated[list[Claim],Field(max_length=100)]
    @model_validator(mode="after")
    def check(self):
        ids=[x.claim_id for x in self.claims]
        if len(ids)!=len(set(ids)) or any(not x.startswith(self.qid+"$") for x in ids):
            raise ValueError("Duplicate or mismatched claim identity")
        return self

class Batch(StrictModel):
    films: Annotated[list[Snapshot],Field(min_length=1,max_length=25)]
    @model_validator(mode="after")
    def unique_qids(self):
        if len({f.qid for f in self.films})!=len(self.films):
            raise ValueError("Duplicate film")
        return self

# Resolve only established Wikidata identity links; never title-match.
IDENTITY_SQL="""
SELECT movie_id FROM boxoffice.external_movie_ids x
 JOIN boxoffice.data_sources d ON d.id=x.source_id
 WHERE d.code='wikidata-auto-discovery' AND x.external_id=$1
UNION
SELECT id FROM boxoffice.movies WHERE catalog_source_url='https://www.wikidata.org/wiki/' || $1
"""
async def import_batch(pool,batch:Batch):
    matched=inserted=unlinked=replayed=0
    async with pool.acquire() as conn,conn.transaction():
        for f in batch.films:
            links=await conn.fetch(IDENTITY_SQL,f.qid)
            if len(links)!=1:
                unlinked+=1
                continue
            mid=links[0]["movie_id"]
            matched+=1
            claims=[]
            for claim in sorted(f.claims,key=lambda c:c.claim_id):
                row=claim.model_dump()
                for k in ("amount_minor","lower_minor","upper_minor"):
                    if row[k] is not None:row[k]=str(row[k])
                claims.append(row)
            packed=json.dumps(claims,separators=(",",":"),sort_keys=True)
            # An empty complete snapshot supersedes prior claims removed/deprecated upstream.
            # Avoid inserting empty initial records.
            if not claims and not await conn.fetchval("SELECT EXISTS(SELECT 1 FROM wikidata_finance.snapshots WHERE qid=$1)",f.qid):
                continue
            got=await conn.fetchval("""
              INSERT INTO wikidata_finance.snapshots(movie_id,qid,source_revision,claims)
              VALUES($1,$2,$3,$4::jsonb) ON CONFLICT(qid,source_revision) DO NOTHING RETURNING id
            """,mid,f.qid,f.source_revision,packed)
            if got is not None:
                inserted+=1
            else:
                prev=await conn.fetchrow("SELECT movie_id,claims FROM wikidata_finance.snapshots WHERE qid=$1 AND source_revision=$2",f.qid,f.source_revision)
                if prev is None or prev["movie_id"]!=mid or json.loads(prev["claims"])!=claims:
                    raise Conflict("Conflicting Wikidata source revision")
                replayed+=1
    return {"matched_movies":matched,"new_snapshots":inserted,"unlinked_movies":unlinked,"replayed":replayed}

async def previously_tracked(pool):
    return [r["qid"] for r in await pool.fetch("SELECT DISTINCT qid FROM wikidata_finance.snapshots ORDER BY qid")]

async def movie_claims(pool,movie_id,cutoff):
    rows=await pool.fetch("""
      SELECT DISTINCT ON (qid) qid,source_revision,observed_at,claims
      FROM wikidata_finance.snapshots
      WHERE movie_id=$1 AND observed_at<=$2
      ORDER BY qid, source_revision DESC,observed_at DESC
    """,movie_id,cutoff)
    return [dict(qid=r["qid"],source_revision=str(r["source_revision"]),observed_at=r["observed_at"],claims=json.loads(r["claims"])) for r in rows]
