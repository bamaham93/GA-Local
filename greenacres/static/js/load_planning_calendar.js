document.addEventListener('DOMContentLoaded', function () {
  const calendarEl = document.getElementById('load-planning-calendar');
  if (!calendarEl || !window.FullCalendar) {
    return;
  }

  const filters = Array.from(
    document.querySelectorAll('.js-calendar-event-filter')
  );
  const dateModeToggle = document.getElementById('calendar-date-mode');
  const eventsUrl = calendarEl.dataset.eventsUrl;
  const scope = calendarEl.dataset.scope || 'active';

  function getDateMode() {
    return dateModeToggle && dateModeToggle.checked ? 'delivery' : 'pickup';
  }

  function syncDateModeClass() {
    document.body.classList.toggle('date-mode-delivery', getDateMode() === 'delivery');
  }

  function getEventsUrl() {
    const params = new URLSearchParams();
    params.set('date_mode', getDateMode());
    params.set('scope', scope);
    filters.forEach(function (checkbox) {
      if (checkbox.checked) {
        params.append('types', checkbox.value);
      }
    });
    const query = params.toString();
    return query ? `${eventsUrl}?${query}` : eventsUrl;
  }

  const calendar = new FullCalendar.Calendar(calendarEl, {
    initialView: 'dayGridMonth',
    headerToolbar: {
      left: 'prev,next today',
      center: 'title',
      right: 'timeGridWeek,dayGridTwoWeek,dayGridMonth',
    },
    buttonText: {
      today: 'Today',
      timeGridWeek: 'Week',
      dayGridTwoWeek: '2 Week',
      dayGridMonth: 'Month',
    },
    views: {
      dayGridTwoWeek: {
        type: 'dayGrid',
        duration: { weeks: 2 },
      },
    },
    navLinks: true,
    dayMaxEvents: true,
    height: 'auto',
    events: function (_info, successCallback, failureCallback) {
      fetch(getEventsUrl(), {
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
        },
      })
        .then(function (response) {
          if (!response.ok) {
            throw new Error(
              `Unable to load calendar events (HTTP ${response.status})`
            );
          }
          return response.json();
        })
        .then(function (payload) {
          successCallback(payload.events || []);
        })
        .catch(function (error) {
          console.error(error);
          failureCallback(error);
        });
    },
    eventDidMount: function (info) {
      const notes = info.event.extendedProps.notes;
      if (notes) {
        info.el.setAttribute('title', notes);
      }
    },
  });

  filters.forEach(function (checkbox) {
    checkbox.addEventListener('change', function () {
      calendar.refetchEvents();
    });
  });

  if (dateModeToggle) {
    dateModeToggle.addEventListener('change', function () {
      syncDateModeClass();
      calendar.refetchEvents();
    });
  }

  document.addEventListener('autosave:saved', function () {
    calendar.refetchEvents();
  });

  syncDateModeClass();
  calendar.render();
});
