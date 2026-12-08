# Catalyst Radar — extraction ablation

Two extractors, one corpus, one schema. This is what they do with the same text: how often they answered at all, how often the guards let them through, and how far apart they are on the sources both of them read.

Every rate is printed with the count it is a rate of. An agreement rate over three sources is not an agreement rate, and the denominators are shown so that nobody has to guess them.

**Channel:** news

## What each extractor did

| | gemini:gemini-3.8-flash | hf-zero:donne4real/catalyst-radar-extractor |
|---|---|---|
| Sources attempted | 10536 | 300 |
| Answered | 10518 | 299 |
| Usable as events | 3912 | 64 |
| Judge: not an event | 6606 | 232 |
| Rejected: ticker | 0 | 1 |
| Rejected: quotation | 0 | 2 |
| Unusable reply | 18 | 1 |
| Said 'unclear' about the direction | 2476 | 34 |
| Schema-validity rate | 99.8% | 99.7% |
| Guard-acceptance rate | 37.2% | 21.4% |

## How far apart they are

**Sources both answered:** 299

| Judgement | Agreement | Count |
|---|---|---|
| Is this an event at all | 73.2% | 219/299 |
| Which company | 93.9% | 46/49 |
| What kind of event | 70.9% | 212/299 |
| Which direction | 97.6% | 40/41 |
| All three at once | 57.7% | 15/26 |

On 165 of the 299 shared sources, exactly one of the two named a company. Those are counted separately above rather than folded into the agreement rate, because agreement is not defined where only one model answered.

Agreement beyond chance on the direction call: κ = 0.949. Chance agreement is what two models that know nothing of each other would produce on the same split; the gap between the two numbers is the part of the agreement that means something.

## Against the hand-labelled sample

| | gemini:gemini-3.8-flash | hf-zero:donne4real/catalyst-radar-extractor |
|---|---|---|
| Labelled sources | 50 | 50 |
| Scored | 50 | 50 |
| Precision | 90.9% | 44.4% |
| Recall | 90.9% | 36.4% |
| Right company, when it is an event | 90.9% | 36.4% |

**This report does not pick a winner.** It measures the gap between two models reading the same text. Which one the system uses has to follow from that measurement — and if the gap is small, that is a finding about the task, not a reason to pick the one that scored higher.

