{% test in_range(model, column_name, min_value, max_value) %}

-- A test fails if this returns any rows. Nulls are left to not_null.
select {{ column_name }}
from {{ model }}
where {{ column_name }} < {{ min_value }}
   or {{ column_name }} > {{ max_value }}

{% endtest %}
