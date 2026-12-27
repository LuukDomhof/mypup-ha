# MyPup Dashboard Examples

Replace `sensor.mypup_my_pickup_point_*` below with your own MyPup sensor entity IDs if your pickup point has a different name.

---

## 1. Basic Home Assistant (Built-in Markdown Card)

Works out of the box on any Home Assistant installation with **no custom frontend cards** required.

### 1.1 Ready for Pickup
![Basic Ready for Pickup](docs/images/basic-ready.png)

```yaml
type: markdown
title: Parcels Ready for Pickup
content: |
  {% set parcels = state_attr('sensor.mypup_my_pickup_point_parcels_ready_for_pickup', 'parcels') or [] %}
  {% if parcels | count == 0 %}
  No MyPup parcels ready for pickup.
  {% else %}
  {%- for p in parcels %}
  - **{{ p.description or p.reference_no }}** — Ready • Locker **{{ p.locker }}** • PIN: `{{ p.pin or 'N/A' }}`
  {%- endfor %}
  {% endif %}
```

### 1.2 Incoming / On Their Way
![Basic Incoming Parcels](docs/images/basic-incoming.png)

```yaml
type: markdown
title: Incoming Parcels
content: |
  {% set parcels = state_attr('sensor.mypup_my_pickup_point_incoming_parcels', 'parcels') or [] %}
  {% if parcels | count == 0 %}
  No incoming MyPup parcels.
  {% else %}
  {%- for p in parcels %}
  - **{{ p.description or p.reference_no }}** — {{ p.state_code }}
  {%- endfor %}
  {% endif %}
```

### 1.3 Previous Parcels
![Basic Previous Parcels](docs/images/basic-previous.png)

```yaml
type: markdown
title: Previous Parcels
content: |
  {% set parcels = state_attr('sensor.mypup_my_pickup_point_previous_parcels', 'parcels') or [] %}
  {% if parcels | count == 0 %}
  No previous MyPup parcels.
  {% else %}
  {%- for p in parcels[:10] %}
  - **{{ p.description or p.reference_no }}** — {{ p.state_code }}
  {%- endfor %}
  {% endif %}
```

### 1.4 All Parcels
![Basic All Parcels](docs/images/basic-all.png)

```yaml
type: markdown
title: All Parcels
content: |
  {% set parcels = state_attr('sensor.mypup_my_pickup_point_all_parcels', 'parcels') or [] %}
  {% if parcels | count == 0 %}
  No MyPup parcels found.
  {% else %}
  {%- for p in parcels[:10] %}
  {%- if p.state_code == 'ReadyForPickup' %}
  - **{{ p.description or p.reference_no }}** — Ready • Locker **{{ p.locker }}** • PIN: `{{ p.pin or 'N/A' }}`
  {%- else %}
  - **{{ p.description or p.reference_no }}** — {{ p.state_code }}
  {%- endif %}
  {%- endfor %}
  {% endif %}
```

---

## 2. Streamline Card + Mushroom

Requires [Streamline Card](https://github.com/brunosabot/streamline-card) and [Mushroom](https://github.com/piitaya/lovelace-mushroom) from HACS.

### Step 1: Add templates to Dashboard Raw Configuration
Open **Dashboard → ⋮ → Edit dashboard → ⋮ → Raw configuration editor** and paste this at the top (above `views:`):

```yaml
streamline_templates:
  mypup_ready_parcels:
    default:
      - entity: sensor.mypup_my_pickup_point_parcels_ready_for_pickup
    card:
      type: vertical-stack
      cards_javascript: |
        const parcels = states['[[entity]]']?.attributes?.parcels || [];
        if (!parcels.length) {
          return [{ type: 'markdown', content: 'No MyPup parcels ready for pickup.' }];
        }
        return parcels.map((p) => ({
          type: 'custom:mushroom-template-card',
          primary: p.description || p.reference_no,
          secondary: `Ready • Locker ${p.locker} • PIN: ${p.pin || 'N/A'}`,
          icon: 'mdi:package-variant-closed-check',
          icon_color: 'amber',
          tap_action: {
            action: 'perform-action',
            perform_action: 'mypup.unlock_locker',
            data: { shipment_uid: p.shipment_uid },
            confirmation: { text: `Unlock Locker ${p.locker}?` }
          }
        }));

  mypup_incoming_parcels:
    default:
      - entity: sensor.mypup_my_pickup_point_incoming_parcels
    card:
      type: vertical-stack
      cards_javascript: |
        const parcels = states['[[entity]]']?.attributes?.parcels || [];
        if (!parcels.length) {
          return [{ type: 'markdown', content: 'No incoming MyPup parcels.' }];
        }
        return parcels.map((p) => ({
          type: 'custom:mushroom-template-card',
          primary: p.description || p.reference_no,
          secondary: p.state_code,
          icon: 'mdi:truck-delivery',
          icon_color: 'blue',
          tap_action: { action: 'none' }
        }));

  mypup_previous_parcels:
    default:
      - entity: sensor.mypup_my_pickup_point_previous_parcels
      - max_items: 10
    card:
      type: vertical-stack
      cards_javascript: |
        const parcels = (states['[[entity]]']?.attributes?.parcels || []).slice(0, Number('[[max_items]]') || 10);
        if (!parcels.length) {
          return [{ type: 'markdown', content: 'No previous MyPup parcels.' }];
        }
        return parcels.map((p) => ({
          type: 'custom:mushroom-template-card',
          primary: p.description || p.reference_no,
          secondary: p.state_code,
          icon: 'mdi:package-check',
          icon_color: 'grey',
          tap_action: { action: 'none' }
        }));

  mypup_all_parcels:
    default:
      - entity: sensor.mypup_my_pickup_point_all_parcels
      - max_items: 10
    card:
      type: vertical-stack
      cards_javascript: |
        const all = (states['[[entity]]']?.attributes?.parcels || []).slice(0, Number('[[max_items]]') || 10);
        if (!all.length) {
          return [{ type: 'markdown', content: 'No MyPup parcels found.' }];
        }
        return all.map((p) => {
          const isReady = p.state_code === 'ReadyForPickup';
          const isIncoming = ['Registered', 'Arrived', 'WaitForLocker', 'LockerAssigned'].includes(p.state_code);
          return {
            type: 'custom:mushroom-template-card',
            primary: p.description || p.reference_no,
            secondary: isReady ? `Ready • Locker ${p.locker} • PIN: ${p.pin || 'N/A'}` : p.state_code,
            icon: isReady
              ? 'mdi:package-variant-closed-check'
              : isIncoming
                ? 'mdi:truck-delivery'
                : 'mdi:package-check',
            icon_color: isReady ? 'amber' : isIncoming ? 'blue' : 'grey',
            tap_action: isReady
              ? {
                  action: 'perform-action',
                  perform_action: 'mypup.unlock_locker',
                  data: { shipment_uid: p.shipment_uid },
                  confirmation: { text: `Unlock Locker ${p.locker}?` }
                }
              : { action: 'none' }
          };
        });
```

### Step 2: Add the cards (**Add Card → Manual**)

#### 2.1 Ready for Pickup
![Mushroom Ready for Pickup](docs/images/mushroom-ready.png)

```yaml
type: custom:streamline-card
template: mypup_ready_parcels
variables:
  - entity: sensor.mypup_my_pickup_point_parcels_ready_for_pickup
```

#### 2.2 Incoming / On Their Way
![Mushroom Incoming Parcels](docs/images/mushroom-incoming.png)

```yaml
type: custom:streamline-card
template: mypup_incoming_parcels
variables:
  - entity: sensor.mypup_my_pickup_point_incoming_parcels
```

#### 2.3 Previous Parcels
![Mushroom Previous Parcels](docs/images/mushroom-previous.png)

```yaml
type: custom:streamline-card
template: mypup_previous_parcels
variables:
  - entity: sensor.mypup_my_pickup_point_previous_parcels
  - max_items: 10
```

#### 2.4 All Parcels
![Mushroom All Parcels](docs/images/mushroom-all.png)

```yaml
type: custom:streamline-card
template: mypup_all_parcels
variables:
  - entity: sensor.mypup_my_pickup_point_all_parcels
  - max_items: 10
```

---

## 3. Automation Examples

> **Heads up:** When multiple parcels transition in the same polling cycle, MyPup emits one event per parcel with a short delay between them. Use `mode: queued` (or `parallel`) on your automation so Home Assistant doesn't drop the second parcel notification.

### 3.1 Notify When a Parcel Is Ready for Pickup

Replace `event.mypup_my_pickup_point_parcel` and `notify.notify` with your own entity ID and notification service.

```yaml
alias: MyPup Parcel Ready Notification
mode: queued
triggers:
  - trigger: state
    entity_id: event.mypup_my_pickup_point_parcel
    not_from:
      - unavailable
    not_to:
      - unknown
      - unavailable
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type == 'ready' }}"
actions:
  - action: notify.notify
    data:
      title: MyPup parcel ready
      message: >-
        {{ trigger.to_state.attributes.description or trigger.to_state.attributes.reference_no }}
        is ready in locker {{ trigger.to_state.attributes.locker }}.
        PIN: {{ trigger.to_state.attributes.pin or 'N/A' }}
```
