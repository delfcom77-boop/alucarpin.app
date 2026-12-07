'use strict';
(() => {
  const seccion = document.querySelector('#apartado-ayudantes');
  if (!seccion) return;

  const apiFetch = AlucarpinPanel.apiFetch;
  const listaJornadas = document.querySelector('#control-lista-jornadas');
  const listaLiquidaciones = document.querySelector('#control-lista-liquidaciones');
  const filtroAyudante = document.querySelector('#control-filtro-ayudante');
  const filtroTipo = document.querySelector('#control-filtro-tipo');
  const filtroObra = document.querySelector('#control-filtro-obra');
  const filtroDesde = document.querySelector('#control-filtro-desde');
  const filtroHasta = document.querySelector('#control-filtro-hasta');
  const resumen = document.querySelector('#control-ayudantes-resumen');
  const listaResumenObras = document.querySelector('#control-lista-resumen-obras');
  const mensaje = document.querySelector('#control-ayudantes-mensaje');
  const dialogoEdicion = document.querySelector('#control-dialogo-edicion-fichaje');
  const formularioEdicion = document.querySelector('#control-formulario-edicion-fichaje');
  const dialogoPago = document.querySelector('#control-dialogo-pago-ayudante');
  const formularioPago = document.querySelector('#control-formulario-pago-ayudante');
  const formularioLiquidacion = document.querySelector('#control-formulario-liquidacion');
  const mensajeLiquidacion = document.querySelector('#control-liquidacion-mensaje');
  let ayudantes = [];
  let registros = [];
  let destinos = [];
  let actividadesInternas = new Set();
  let presupuestosAceptadosIds = new Set();
  let presupuestosAceptadosNumeros = new Set();
  let catalogoCargado = false;
  let carga = 0;
  let operando = false;
  let fichajeEditando = null;

  const fechaLocalHoy = () => {
    const hoy = new Date();
    hoy.setMinutes(hoy.getMinutes() - hoy.getTimezoneOffset());
    return hoy.toISOString().slice(0, 10);
  };
  const mostrarFecha = valor => String(valor || '').split('-').reverse().join('/');
  const euros = valor => `${Number(valor || 0).toFixed(2)} €`;
  const respuestaOk = async (respuesta, predeterminado) => {
    const datos = await respuesta.json().catch(() => null);
    if (!respuesta.ok) throw new Error(typeof datos?.detail === 'string' ? datos.detail : `${predeterminado} (HTTP ${respuesta.status}).`);
    return datos;
  };
  const mostrarMensaje = (texto, error = false) => {
    mensaje.textContent = texto;
    mensaje.className = error ? 'mensaje error' : 'mensaje';
  };
  const claveAyudanteDia = (ayudanteId, fecha) => `${ayudanteId}:${fecha}`;
  const presupuestoAceptado = registro => {
    if (registro.presupuesto_id !== undefined && registro.presupuesto_id !== null
      && String(registro.presupuesto_id).trim()) {
      return presupuestosAceptadosIds.has(Number(registro.presupuesto_id));
    }
    const numero = String(registro.num_presupuesto || '').trim().toLocaleLowerCase();
    return Boolean(numero && presupuestosAceptadosNumeros.has(numero));
  };
  const categoriaTrabajo = registro => {
    if (registro.tipo_destino === 'faena') return 'faena';
    if (registro.tipo_destino === 'reparacion') return 'reparacion';
    if (registro.tipo_destino === 'presupuesto') {
      return presupuestoAceptado(registro) ? 'presupuesto_aceptado' : 'presupuesto_pendiente';
    }
    if (registro.tipo_destino === 'alucarpin'
      || (registro.tipo_destino === 'pendiente'
        && actividadesInternas.has(claveAyudanteDia(registro.ayudante_id, registro.fecha)))) {
      return 'alucarpin';
    }
    return 'pendiente';
  };
  const tipoTexto = tipo => ({
    faena: 'Faena a 3º',
    presupuesto_aceptado: 'Presupuesto aceptado',
    presupuesto_pendiente: 'Presupuesto pendiente',
    reparacion: 'Reparación',
    alucarpin: 'Faena interna',
    pendiente: 'Pendiente de vincular',
  }[tipo] || tipo || 'Sin indicar');

  function datosTrabajo(registro) {
    const tipo = categoriaTrabajo(registro);
    const id = tipo === 'faena' ? registro.faena_id_vinculada
      : tipo === 'reparacion' ? registro.trabajo_propio_id
      : tipo === 'presupuesto_aceptado' || tipo === 'presupuesto_pendiente' ? registro.presupuesto_id
      : null;
    const identificador = id === null || id === undefined || String(id).trim() === '' ? '' : String(id);
    const cliente = String(registro.cliente || '').trim();
    const obra = String(registro.obra || '').trim();
    const numeroPresupuesto = String(registro.num_presupuesto || '').trim();
    const clave = identificador
      ? `${tipo}:id:${identificador}`
      : `${tipo}:texto:${JSON.stringify([cliente, obra, numeroPresupuesto].map(texto => texto.toLocaleLowerCase()))}`;
    const etiqueta = [
      tipoTexto(tipo),
      cliente || 'Sin cliente',
      obra || 'Sin obra',
      numeroPresupuesto && tipo.startsWith('presupuesto') ? `N.º ${numeroPresupuesto}` : '',
    ].filter(Boolean).join(' · ');
    return { clave, tipo, cliente, obra, identificador, etiqueta };
  }

  function obtenerTrabajos(fuente) {
    const trabajos = new Map();
    fuente.forEach(registro => {
      const trabajo = datosTrabajo(registro);
      if (!trabajos.has(trabajo.clave)) trabajos.set(trabajo.clave, trabajo);
    });
    const etiquetas = new Map();
    trabajos.forEach(trabajo => etiquetas.set(trabajo.etiqueta, (etiquetas.get(trabajo.etiqueta) || 0) + 1));
    return [...trabajos.values()]
      .map(trabajo => {
        const repetido = etiquetas.get(trabajo.etiqueta) > 1 && trabajo.identificador;
        const sufijo = repetido ? ` (#${trabajo.identificador})` : '';
        return { ...trabajo, etiquetaFiltro: `${trabajo.etiqueta}${sufijo}`, obraVisible: `${trabajo.obra || 'Sin obra'}${sufijo}` };
      })
      .sort((a, b) => a.etiquetaFiltro.localeCompare(b.etiquetaFiltro, 'es'));
  }

  function cargarOpcionesObras() {
    const actual = filtroObra.value;
    const trabajos = obtenerTrabajos(registros);
    filtroObra.replaceChildren(new Option('Todas las obras/faenas', ''));
    trabajos.forEach(trabajo => filtroObra.add(new Option(trabajo.etiquetaFiltro, trabajo.clave)));
    filtroObra.value = trabajos.some(trabajo => trabajo.clave === actual) ? actual : '';
  }

  function cargarOpcionesAyudantes() {
    const actual = filtroAyudante.value;
    const selectorLiquidacion = document.querySelector('#control-liquidacion-ayudante');
    const actualLiquidacion = selectorLiquidacion.value;
    filtroAyudante.replaceChildren(new Option('Todos', ''));
    selectorLiquidacion.replaceChildren();
    ayudantes.forEach(ayudante => {
      filtroAyudante.add(new Option(ayudante.nombre, String(ayudante.id)));
      selectorLiquidacion.add(new Option(ayudante.nombre, String(ayudante.id)));
    });
    if ([...filtroAyudante.options].some(opcion => opcion.value === actual)) filtroAyudante.value = actual;
    if ([...selectorLiquidacion.options].some(opcion => opcion.value === actualLiquidacion)) selectorLiquidacion.value = actualLiquidacion;
  }

  function registrosFiltrados() {
    if (filtroDesde.value && filtroHasta.value && filtroDesde.value > filtroHasta.value) {
      throw new Error('La fecha Desde no puede ser posterior a Hasta.');
    }
    return registros.filter(registro =>
      (!filtroAyudante.value || String(registro.ayudante_id) === filtroAyudante.value)
      && (!filtroTipo.value || (filtroTipo.value === 'pendiente'
        ? !registro.faena_id_vinculada && !registro.presupuesto_id && !registro.trabajo_propio_id && !registro.num_presupuesto
        : categoriaTrabajo(registro) === filtroTipo.value))
      && (!filtroObra.value || datosTrabajo(registro).clave === filtroObra.value)
      && (!filtroDesde.value || registro.fecha >= filtroDesde.value)
      && (!filtroHasta.value || registro.fecha <= filtroHasta.value)
    );
  }

  function pintarResumenObras(visibles) {
    const trabajos = new Map(obtenerTrabajos(registros).map(trabajo => [trabajo.clave, trabajo]));
    const grupos = new Map();
    visibles.forEach(registro => {
      const trabajo = trabajos.get(datosTrabajo(registro).clave);
      let grupo = grupos.get(trabajo.clave);
      if (!grupo) {
        grupo = { ...trabajo, dias: new Set() };
        grupos.set(trabajo.clave, grupo);
      }
      grupo.dias.add(claveAyudanteDia(registro.ayudante_id, registro.fecha));
    });
    listaResumenObras.replaceChildren();
    if (!grupos.size) {
      listaResumenObras.innerHTML = '<tr><td colspan="4">No hay obras o faenas con estos filtros.</td></tr>';
      return;
    }
    [...grupos.values()]
      .sort((a, b) => a.etiquetaFiltro.localeCompare(b.etiquetaFiltro, 'es'))
      .forEach(grupo => {
        const fila = document.createElement('tr');
        [
          tipoTexto(grupo.tipo),
          grupo.cliente || 'Sin cliente',
          grupo.obraVisible,
          String(grupo.dias.size),
        ].forEach(texto => {
          const celda = document.createElement('td');
          celda.textContent = texto;
          fila.appendChild(celda);
        });
        listaResumenObras.appendChild(fila);
      });
  }

  function pintarJornadas() {
    listaJornadas.replaceChildren();
    let visibles;
    try {
      visibles = registrosFiltrados();
    } catch (error) {
      resumen.textContent = error.message;
      resumen.className = 'mensaje error';
      listaResumenObras.innerHTML = '<tr><td colspan="4">Corrige el rango de fechas para consultar.</td></tr>';
      listaJornadas.innerHTML = '<tr><td colspan="9">Corrige el rango de fechas para consultar.</td></tr>';
      return;
    }
    pintarResumenObras(visibles);
    resumen.className = 'mensaje';
    const jornadasPorDia = new Map();
    visibles.forEach(registro => {
      const clave = claveAyudanteDia(registro.ayudante_id, registro.fecha);
      if (!jornadasPorDia.has(clave)) jornadasPorDia.set(clave, registro);
    });
    const jornadas = [...jornadasPorDia.values()];
    const noPagadas = jornadas.filter(registro => registro.estadoPago === 'No pagado').length;
    const parcialmentePagadas = jornadas.filter(registro => registro.estadoPago === 'Parcial').length;
    resumen.textContent = `${visibles.length} ${visibles.length === 1 ? 'fichaje' : 'fichajes'} · `
      + `${jornadas.length} ${jornadas.length === 1 ? 'día de ayudante' : 'días de ayudantes'} · `
      + `${noPagadas} ${noPagadas === 1 ? 'pendiente' : 'pendientes'} de pago · `
      + `${parcialmentePagadas} ${parcialmentePagadas === 1 ? 'parcial' : 'parciales'}`;
    if (!visibles.length) {
      listaJornadas.innerHTML = '<tr><td colspan="9">No hay jornadas con estos filtros.</td></tr>';
      return;
    }
    visibles.forEach(registro => {
      const mostrarPagoDelDia = jornadasPorDia.get(claveAyudanteDia(registro.ayudante_id, registro.fecha)) === registro;
      const fila = document.createElement('tr');
      fila.className = registro.estadoPago === 'Pagado' ? 'pagado' : registro.estadoPago === 'Parcial' ? 'parcial' : 'pendiente';
      const valores = [
        mostrarFecha(registro.fecha),
        registro.nombreAyudante,
        tipoTexto(categoriaTrabajo(registro)),
        registro.cliente,
        registro.obra,
        mostrarPagoDelDia ? (registro.revisionPago ? 'Revisar' : euros(registro.pago?.importe)) : 'Mismo día',
        mostrarPagoDelDia ? (registro.revisionPago ? 'Revisar' : euros(registro.pago?.importe_pagado)) : 'Mismo día',
        registro.revisionPago ? 'Revisión necesaria' : registro.estadoPago,
      ];
      valores.forEach(texto => {
        const celda = document.createElement('td');
        celda.textContent = texto || '';
        fila.appendChild(celda);
      });
      const acciones = document.createElement('td');
      acciones.className = 'acciones';
      const editar = document.createElement('button');
      editar.type = 'button';
      editar.textContent = 'Editar';
      editar.disabled = !catalogoCargado;
      editar.onclick = () => abrirEdicion(registro);
      const validar = document.createElement('button');
      validar.type = 'button';
      validar.textContent = registro.estado_revision === 'Validado' ? 'Validado' : 'Validar';
      validar.disabled = registro.estado_revision === 'Validado';
      validar.onclick = () => validarFichaje(registro);
      acciones.append(editar, validar);
      if (mostrarPagoDelDia) {
        const pago = document.createElement('button');
        pago.type = 'button';
        pago.textContent = 'Pago';
        pago.disabled = registro.revisionPago || Boolean(registro.pago?.gasto_id);
        pago.title = pago.disabled ? 'Este pago requiere revisar el registro histórico en Gastos.' : 'Modificar el pago de todo el día de este ayudante';
        pago.onclick = () => abrirPago(registro);
        acciones.appendChild(pago);
      }
      const borrar = document.createElement('button');
      borrar.type = 'button';
      borrar.className = 'borrar';
      borrar.textContent = 'Borrar';
      borrar.onclick = () => borrarFichaje(registro);
      acciones.appendChild(borrar);
      fila.appendChild(acciones);
      listaJornadas.appendChild(fila);
    });
  }

  async function cargarCatalogo() {
    if (catalogoCargado) return;
    destinos = await AlucarpinCatalogo.cargar(apiFetch);
    const selector = document.querySelector('#control-fichaje-destino');
    selector.replaceChildren(new Option('Sin vincular', ''));
    destinos.forEach(destino => {
      const opcion = document.createElement('option');
      opcion.value = destino.referencia;
      opcion.textContent = [
        tipoTexto(destino.tipo),
        `#${destino.id}`,
        destino.cliente,
        destino.obra,
        destino.num_presupuesto,
      ].filter(Boolean).join(' · ');
      selector.appendChild(opcion);
    });
    catalogoCargado = true;
  }

  async function cargarLiquidaciones() {
    const parametros = new URLSearchParams();
    if (filtroAyudante.value) parametros.set('ayudante_id', filtroAyudante.value);
    if (filtroDesde.value) parametros.set('desde', filtroDesde.value);
    if (filtroHasta.value) parametros.set('hasta', filtroHasta.value);
    const respuesta = await apiFetch(`/liquidaciones?${parametros}`);
    const lista = await respuestaOk(respuesta, 'No se pudieron cargar las liquidaciones');
    listaLiquidaciones.replaceChildren();
    if (!lista.length) {
      listaLiquidaciones.innerHTML = '<tr><td colspan="8">No hay liquidaciones en este periodo.</td></tr>';
      return;
    }
    lista.forEach(liquidacion => {
      const fila = document.createElement('tr');
      fila.className = liquidacion.estado === 'Pagado' ? 'pagado' : 'pendiente';
      [
        liquidacion.ayudante,
        `${mostrarFecha(liquidacion.desde)} - ${mostrarFecha(liquidacion.hasta)}`,
        String(liquidacion.dias),
        euros(liquidacion.total),
        euros(liquidacion.importe_pagado),
        euros(liquidacion.pendiente),
        liquidacion.estado,
      ].forEach(texto => {
        const celda = document.createElement('td');
        celda.textContent = texto;
        fila.appendChild(celda);
      });
      const acciones = document.createElement('td');
      acciones.className = 'acciones';
      const pagado = document.createElement('input');
      pagado.type = 'number';
      pagado.min = '0';
      pagado.step = '0.01';
      pagado.value = liquidacion.importe_pagado;
      pagado.setAttribute('aria-label', `Importe pagado de ${liquidacion.ayudante}`);
      const guardar = document.createElement('button');
      guardar.type = 'button';
      guardar.textContent = 'Actualizar pago';
      guardar.onclick = async () => {
        guardar.disabled = true;
        try {
          const importePagado = Number(pagado.value);
          if (!Number.isFinite(importePagado) || importePagado < 0) throw new Error('Indica un importe pagado válido.');
          await respuestaOk(await apiFetch(`/liquidaciones/${liquidacion.id}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              ayudante_id: liquidacion.ayudante_id,
              desde: liquidacion.desde,
              hasta: liquidacion.hasta,
              precio_dia: liquidacion.precio_dia,
              importe_pagado: importePagado,
              fecha_pago: importePagado > 0 ? fechaLocalHoy() : null,
            }),
          }), 'No se pudo actualizar la liquidación');
          await cargarLiquidaciones();
          mostrarMensaje('Pago de la liquidación actualizado.');
        } catch (error) {
          mostrarMensaje(error.message, true);
        } finally {
          guardar.disabled = false;
        }
      };
      const borrar = document.createElement('button');
      borrar.type = 'button';
      borrar.className = 'borrar';
      borrar.textContent = 'Borrar';
      borrar.onclick = async () => {
        if (!confirm(`¿Borrar la liquidación de ${liquidacion.ayudante}?`)) return;
        borrar.disabled = true;
        try {
          await respuestaOk(await apiFetch(`/liquidaciones/${liquidacion.id}`, { method: 'DELETE' }), 'No se pudo borrar la liquidación');
          await cargarLiquidaciones();
          mostrarMensaje('Liquidación borrada.');
        } catch (error) {
          mostrarMensaje(error.message, true);
        } finally {
          borrar.disabled = false;
        }
      };
      acciones.append(pagado, guardar, borrar);
      fila.appendChild(acciones);
      listaLiquidaciones.appendChild(fila);
    });
  }

  async function cargar() {
    const idCarga = ++carga;
    const boton = document.querySelector('#control-ayudantes-actualizar');
    boton.disabled = true;
    resumen.textContent = 'Cargando jornadas...';
    resumen.className = 'mensaje';
    mostrarMensaje('');
    try {
      const [respuestaAyudantes, respuestaTrabajos, respuestaDias] = await Promise.all([
        apiFetch('/ayudantes', { cache: 'no-store' }),
        apiFetch('/trabajos', { cache: 'no-store' }),
        apiFetch('/mis-dias', { cache: 'no-store' }),
      ]);
      ayudantes = await respuestaOk(respuestaAyudantes, 'No se pudieron cargar los ayudantes');
      const trabajos = await respuestaOk(respuestaTrabajos, 'No se pudieron cargar los trabajos');
      const dias = await respuestaOk(respuestaDias, 'No se pudieron cargar tus días');
      presupuestosAceptadosIds = new Set(trabajos
        .filter(trabajo => trabajo.origen === 'presupuesto' && trabajo.estado === 'Aceptado')
        .map(trabajo => Number(trabajo.origen_id)));
      presupuestosAceptadosNumeros = new Set(trabajos
        .filter(trabajo => trabajo.origen === 'presupuesto' && trabajo.estado === 'Aceptado' && trabajo.num_presupuesto)
        .map(trabajo => String(trabajo.num_presupuesto).trim().toLocaleLowerCase()));
      actividadesInternas = new Set();
      dias.filter(dia => dia.tipo === 'alucarpin').forEach(dia => {
        (dia.ayudantes || []).forEach(ayudante => {
          actividadesInternas.add(claveAyudanteDia(ayudante.id, dia.fecha));
        });
      });
      cargarOpcionesAyudantes();
      const grupos = await Promise.all(ayudantes.map(async ayudante => {
        const respuesta = await apiFetch(`/ayudantes/${ayudante.id}/fichajes`, { cache: 'no-store' });
        const fichajes = await respuestaOk(respuesta, `No se pudieron cargar las jornadas de ${ayudante.nombre}`);
        if (!fichajes.length) return [];
        const fechas = fichajes.map(fichaje => fichaje.fecha).sort();
        const respuestaPagos = await apiFetch(`/ayudantes/${ayudante.id}/jornadas-pago?desde=${fechas[0]}&hasta=${fechas[fechas.length - 1]}`);
        const pagos = await respuestaOk(respuestaPagos, `No se pudieron cargar los pagos de ${ayudante.nombre}`);
        const pagosPorFecha = new Map(pagos.map(jornada => [jornada.fecha, jornada]));
        return fichajes.map(fichaje => {
          const jornada = pagosPorFecha.get(fichaje.fecha);
          if (!jornada) throw new Error(`Falta el resumen de pago del ${mostrarFecha(fichaje.fecha)} de ${ayudante.nombre}.`);
          return {
            ...fichaje,
            nombreAyudante: ayudante.nombre,
            pago: jornada.pago,
            revisionPago: Boolean(jornada.revision),
            estadoPago: jornada.revision ? 'Revisar' : jornada.pago.estado_pago,
          };
        });
      }));
      if (idCarga !== carga) return;
      registros = grupos.flat().sort((a, b) => b.fecha.localeCompare(a.fecha) || b.id - a.id);
      cargarOpcionesObras();
      try {
        await cargarCatalogo();
      } catch (error) {
        mostrarMensaje(`No se cargaron los destinos para corregir vínculos: ${error.message}`, true);
      }
      pintarJornadas();
      await cargarLiquidaciones();
    } catch (error) {
      if (idCarga !== carga) return;
      resumen.textContent = error.message;
      resumen.className = 'mensaje error';
      listaResumenObras.innerHTML = '<tr><td colspan="4">No se pudieron cargar las obras o faenas.</td></tr>';
      listaJornadas.innerHTML = '<tr><td colspan="9">No se pudieron cargar las jornadas. Actualiza para volver a intentarlo.</td></tr>';
    } finally {
      if (idCarga === carga) boton.disabled = false;
    }
  }

  function abrirEdicion(registro) {
    fichajeEditando = registro;
    const selector = document.querySelector('#control-fichaje-destino');
    document.querySelector('#control-fichaje-id').value = registro.id;
    document.querySelector('#control-fichaje-fecha').value = registro.fecha;
    document.querySelector('#control-fichaje-tipo').value = registro.tipo_destino || 'pendiente';
    document.querySelector('#control-fichaje-cliente').value = registro.cliente || '';
    document.querySelector('#control-fichaje-obra').value = registro.obra || '';
    document.querySelector('#control-fichaje-ubicacion').value = registro.ubicacion || '';
    document.querySelector('#control-fichaje-poblacion').value = registro.poblacion || '';
    selector.value = registro.faena_id_vinculada ? `faena:${registro.faena_id_vinculada}`
      : registro.presupuesto_id ? `presupuesto:${registro.presupuesto_id}`
      : registro.trabajo_propio_id ? `reparacion:${registro.trabajo_propio_id}` : '';
    if (registro.num_presupuesto && !selector.value) {
      const destino = destinos.find(item => item.tipo === 'presupuesto' && item.num_presupuesto === registro.num_presupuesto);
      selector.value = destino?.referencia || '';
    }
    const tieneVinculo = Boolean(registro.faena_id_vinculada || registro.presupuesto_id
      || registro.trabajo_propio_id || registro.num_presupuesto);
    const destinoNoDisponible = tieneVinculo && !selector.value;
    const botonGuardar = formularioEdicion.querySelector('button[type="submit"]');
    botonGuardar.disabled = destinoNoDisponible;
    const mensajeEdicion = document.querySelector('#control-edicion-fichaje-mensaje');
    mensajeEdicion.textContent = destinoNoDisponible
      ? 'El destino actual no está disponible. Actualiza el catálogo antes de guardar para no perder la vinculación.'
      : '';
    mensajeEdicion.className = 'mensaje';
    dialogoEdicion.showModal();
  }

  formularioEdicion.addEventListener('submit', async event => {
    event.preventDefault();
    const boton = formularioEdicion.querySelector('button[type="submit"]');
    if (operando || !fichajeEditando) return;
    operando = true;
    boton.disabled = true;
    const id = document.querySelector('#control-fichaje-id').value;
    const destino = document.querySelector('#control-fichaje-destino').value;
    const datos = {
      fecha: document.querySelector('#control-fichaje-fecha').value,
      tipo_destino: destino ? destino.split(':')[0] : document.querySelector('#control-fichaje-tipo').value,
      cliente: document.querySelector('#control-fichaje-cliente').value,
      obra: document.querySelector('#control-fichaje-obra').value,
      ubicacion: document.querySelector('#control-fichaje-ubicacion').value,
      poblacion: document.querySelector('#control-fichaje-poblacion').value,
      obra_catalogo: destino || null,
    };
    try {
      await respuestaOk(await apiFetch(`/fichajes/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(datos),
      }), 'No se pudo modificar la jornada');
      dialogoEdicion.close();
      await cargar();
      mostrarMensaje(destino ? 'Jornada actualizada y vinculada.' : 'Jornada actualizada; queda pendiente de vincular.');
    } catch (error) {
      document.querySelector('#control-edicion-fichaje-mensaje').textContent = error.message;
      document.querySelector('#control-edicion-fichaje-mensaje').className = 'mensaje error';
    } finally {
      operando = false;
      boton.disabled = false;
    }
  });

  async function validarFichaje(registro) {
    try {
      await respuestaOk(await apiFetch(`/fichajes/${registro.id}/validacion`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ estado: 'Validado' }),
      }), 'No se pudo validar la jornada');
      await cargar();
      mostrarMensaje('Jornada validada.');
    } catch (error) {
      mostrarMensaje(error.message, true);
    }
  }

  async function borrarFichaje(registro) {
    if (!confirm(`¿Borrar la jornada de ${registro.nombreAyudante} del ${mostrarFecha(registro.fecha)}?`)) return;
    try {
      await respuestaOk(await apiFetch(`/fichajes/${registro.id}`, { method: 'DELETE' }), 'No se pudo borrar la jornada');
      await cargar();
      mostrarMensaje('Jornada borrada.');
    } catch (error) {
      mostrarMensaje(error.message, true);
    }
  }

  async function abrirPago(registro) {
    const mensajePago = document.querySelector('#control-pago-mensaje');
    mensajePago.textContent = 'Cargando pago...';
    mensajePago.className = 'mensaje';
    document.querySelector('#control-pago-fichaje-id').value = registro.id;
    document.querySelector('#control-pago-contexto').textContent = `${registro.nombreAyudante} · ${mostrarFecha(registro.fecha)}`;
    dialogoPago.showModal();
    try {
      const pago = await respuestaOk(await apiFetch(`/fichajes/${registro.id}/pago`), 'No se pudo cargar el pago');
      if (pago.revision || pago.gasto_id) throw new Error('Este pago necesita revisión desde Gastos; no se ha modificado.');
      document.querySelector('#control-pago-importe').value = pago.importe;
      document.querySelector('#control-pago-pagado').value = pago.importe_pagado;
      document.querySelector('#control-pago-forma').value = pago.forma_pago || 'Efectivo';
      mensajePago.textContent = '';
    } catch (error) {
      mensajePago.textContent = error.message;
      mensajePago.className = 'mensaje error';
      formularioPago.querySelector('button[type="submit"]').disabled = true;
    }
  }

  formularioPago.addEventListener('submit', async event => {
    event.preventDefault();
    const boton = formularioPago.querySelector('button[type="submit"]');
    if (operando) return;
    operando = true;
    boton.disabled = true;
    try {
      const importe = Number(document.querySelector('#control-pago-importe').value);
      const importePagado = Number(document.querySelector('#control-pago-pagado').value);
      if (![importe, importePagado].every(valor => Number.isFinite(valor) && valor >= 0)) {
        throw new Error('Los importes deben ser números iguales o superiores a cero.');
      }
      await respuestaOk(await apiFetch(`/fichajes/${document.querySelector('#control-pago-fichaje-id').value}/pago`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          importe,
          importe_pagado: importePagado,
          forma_pago: document.querySelector('#control-pago-forma').value,
        }),
      }), 'No se pudo guardar el pago');
      dialogoPago.close();
      await cargar();
      mostrarMensaje('Pago de jornada actualizado.');
    } catch (error) {
      document.querySelector('#control-pago-mensaje').textContent = error.message;
      document.querySelector('#control-pago-mensaje').className = 'mensaje error';
    } finally {
      operando = false;
      boton.disabled = false;
    }
  });

  formularioLiquidacion.addEventListener('submit', async event => {
    event.preventDefault();
    const boton = formularioLiquidacion.querySelector('button[type="submit"]');
    if (operando) return;
    operando = true;
    boton.disabled = true;
    try {
      const desde = document.querySelector('#control-liquidacion-desde').value;
      const hasta = document.querySelector('#control-liquidacion-hasta').value;
      if (desde > hasta) throw new Error('La fecha Desde no puede ser posterior a Hasta.');
      const importePagado = Number(document.querySelector('#control-liquidacion-pagado').value);
      const precioDia = Number(document.querySelector('#control-liquidacion-precio').value);
      if (![importePagado, precioDia].every(valor => Number.isFinite(valor) && valor >= 0)) {
        throw new Error('Los importes deben ser números iguales o superiores a cero.');
      }
      const respuesta = await apiFetch('/liquidaciones', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ayudante_id: Number(document.querySelector('#control-liquidacion-ayudante').value),
          desde,
          hasta,
          precio_dia: precioDia,
          importe_pagado: importePagado,
          fecha_pago: importePagado > 0 ? fechaLocalHoy() : null,
        }),
      });
      const resultado = await respuestaOk(respuesta, 'No se pudo guardar la liquidación');
      mensajeLiquidacion.textContent = `Liquidación ${resultado.accion}: ${euros(resultado.total)}.`;
      mensajeLiquidacion.className = 'mensaje exito';
      await cargarLiquidaciones();
    } catch (error) {
      mensajeLiquidacion.textContent = error.message;
      mensajeLiquidacion.className = 'mensaje error';
    } finally {
      operando = false;
      boton.disabled = false;
    }
  });

  document.querySelector('#control-ayudantes-actualizar').addEventListener('click', () => cargar());
  [filtroAyudante, filtroTipo, filtroObra, filtroDesde, filtroHasta].forEach(control =>
    control.addEventListener('change', () => {
      pintarJornadas();
      if (control === filtroAyudante || control === filtroDesde || control === filtroHasta) {
        cargarLiquidaciones().catch(error => mostrarMensaje(error.message, true));
      }
    })
  );
  document.querySelector('#control-cancelar-edicion-fichaje').addEventListener('click', () => dialogoEdicion.close());
  document.querySelector('#control-cancelar-pago-ayudante').addEventListener('click', () => dialogoPago.close());
  dialogoPago.addEventListener('close', () => {
    formularioPago.querySelector('button[type="submit"]').disabled = false;
  });
  window.AlucarpinControlAyudantes = { cargar };
})();
