import { useCallback, useEffect, useRef, useState, type DragEvent } from 'react'
import { api, ErrorApi, formato, type CargaDataset, type Dataset, type Reentrenamiento } from '../api'
import { Aviso, Encabezado } from '../components/comunes'
import ResultadoReentrenamiento from '../components/ResultadoReentrenamiento'

/** Los tres contadores de una carga: nuevas (se guardan), duplicadas e inválidas (no se guardan). */
function Contadores({ cargadas, duplicadas, invalidas }: { cargadas: number; duplicadas: number; invalidas: number }) {
  const items = [
    { valor: cargadas, rotulo: 'Cargadas', detalle: 'filas nuevas guardadas en la base', color: 'var(--tiempo)' },
    { valor: duplicadas, rotulo: 'Duplicadas', detalle: 'ya estaban en la base o repetidas en el archivo', color: 'var(--ambar)' },
    { valor: invalidas, rotulo: 'Inválidas', detalle: 'datos vacíos, mal escritos o fuera de rango', color: 'var(--tarde)' },
  ]
  return (
    <div className="contadores">
      {items.map((i) => (
        <div key={i.rotulo} className="contador" style={{ borderTopColor: i.color }}>
          <span className="contador-valor num">{formato.entero(i.valor)}</span>
          <span className="contador-rotulo">{i.rotulo}</span>
          <span className="contador-detalle">{i.detalle}</span>
        </div>
      ))}
    </div>
  )
}

export default function Datos({ alCambiarModelo }: { alCambiarModelo: () => void }) {
  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [error, setError] = useState<string | null>(null)
  const [archivo, setArchivo] = useState<File | null>(null)
  const [modo, setModo] = useState<'agregar' | 'reemplazar'>('agregar')
  const [reentrenar, setReentrenar] = useState(true)
  const [subiendo, setSubiendo] = useState(false)
  const [arrastrando, setArrastrando] = useState(false)
  const [resultado, setResultado] = useState<CargaDataset | null>(null)
  const [errorCarga, setErrorCarga] = useState<string | null>(null)
  const entrada = useRef<HTMLInputElement>(null)
  const [buscar, setBuscar] = useState(false)
  const [entrenando, setEntrenando] = useState(false)
  const [entreno, setEntreno] = useState<Reentrenamiento | null>(null)
  const [errorEntreno, setErrorEntreno] = useState<string | null>(null)

  const cargar = useCallback(() => {
    api
      .datasets()
      .then((d) => {
        setDatasets(d)
        setError(null)
      })
      .catch((e: ErrorApi) => setError(e.message))
  }, [])

  useEffect(cargar, [cargar])

  const elegir = (f: File | undefined) => {
    if (!f) return
    setArchivo(f)
    setResultado(null)
    setErrorCarga(f.name.toLowerCase().endsWith('.csv') ? null : 'El archivo debe ser un CSV (.csv).')
  }

  const soltar = (e: DragEvent) => {
    e.preventDefault()
    setArrastrando(false)
    elegir(e.dataTransfer.files[0])
  }

  const subir = async () => {
    if (!archivo) return
    setSubiendo(true)
    setErrorCarga(null)
    setResultado(null)
    try {
      const r = await api.subirDataset(archivo, modo, reentrenar)
      setResultado(r)
      setArchivo(null)
      if (entrada.current) entrada.current.value = ''
      cargar()
      if (r.reentrenamiento) alCambiarModelo()
    } catch (e) {
      setErrorCarga((e as ErrorApi).message)
    } finally {
      setSubiendo(false)
    }
  }

  const entrenarAhora = async () => {
    setEntrenando(true)
    setEntreno(null)
    setErrorEntreno(null)
    try {
      setEntreno(await api.reentrenar(buscar))
      alCambiarModelo()
    } catch (e) {
      setErrorEntreno((e as ErrorApi).message)
    } finally {
      setEntrenando(false)
    }
  }

  const activos = datasets.filter((d) => d.activo).reduce((a, d) => a + d.filas_cargadas, 0)
  const baseVacia = datasets.length === 0

  return (
    <>
      <Encabezado titulo="Datos de entrenamiento">
        Carga pedidos con su resultado real de entrega. Cada fila se revisa: las nuevas se guardan en la base de datos, y las
        duplicadas o inválidas se cuentan pero no se cargan.
      </Encabezado>

      {baseVacia && !error && (
        <Aviso tipo="atencion" titulo="La base de datos está vacía">
          Carga el primer archivo CSV para registrar los datos y entrenar la primera versión del modelo.
        </Aviso>
      )}

      <div className="rejilla-datos" style={{ marginTop: baseVacia ? '1.5rem' : 0 }}>
        <section className="bloque">
          <div className="bloque-titulo">
            <h2>{baseVacia ? 'Carga inicial' : 'Actualizar registros'}</h2>
          </div>
          <div className="pila">
            <label
              className={`zona-carga ${arrastrando ? 'arrastrando' : ''}`}
              onDragOver={(e) => {
                e.preventDefault()
                setArrastrando(true)
              }}
              onDragLeave={() => setArrastrando(false)}
              onDrop={soltar}
            >
              <input ref={entrada} type="file" accept=".csv,text/csv" onChange={(e) => elegir(e.target.files?.[0])} />
              <svg width="36" height="36" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M6 2h8l5 5v15H6z" fill="none" stroke="#4f5e69" strokeWidth="1.5" />
                <path d="M14 2v5h5M12.5 18v-7M9.5 13.5l3-3 3 3" fill="none" stroke="#4f5e69" strokeWidth="1.5" />
              </svg>
              {archivo ? (
                <>
                  <strong>{archivo.name}</strong>
                  <span className="ayuda">{(archivo.size / 1024 / 1024).toFixed(1).replace('.', ',')} MB. Selecciona otro archivo para cambiarlo.</span>
                </>
              ) : (
                <>
                  <strong>Arrastra un CSV o selecciónalo</strong>
                  <span className="ayuda">Formato original de DataCo</span>
                </>
              )}
            </label>

            <div className="campo">
              <span className="rotulo" id="modo-carga">
                Qué hacer con los registros actuales
              </span>
              <div className="segmentado" role="group" aria-labelledby="modo-carga">
                <button type="button" aria-pressed={modo === 'agregar'} onClick={() => setModo('agregar')}>
                  Agregar a los existentes
                </button>
                <button type="button" aria-pressed={modo === 'reemplazar'} onClick={() => setModo('reemplazar')}>
                  Reemplazarlos
                </button>
              </div>
              <span className="ayuda">
                {modo === 'agregar'
                  ? 'Se guardan solo las filas nuevas; las duplicadas se cuentan y se descartan.'
                  : 'Los archivos anteriores quedan inactivos. Se entrena con este archivo y con las predicciones que tienen resultado real.'}
              </span>
            </div>

            <label className="casilla">
              <input type="checkbox" checked={reentrenar} onChange={(e) => setReentrenar(e.target.checked)} />
              <span>{baseVacia ? 'Entrenar el primer modelo después de cargar' : 'Entrenar una nueva versión del modelo después de cargar'}</span>
            </label>

            <div className="acciones">
              <button className="boton boton-principal" onClick={subir} disabled={!archivo || subiendo || !!errorCarga}>
                {subiendo ? (reentrenar ? 'Revisando, cargando y entrenando…' : 'Revisando y cargando…') : 'Cargar archivo'}
              </button>
            </div>

            {errorCarga && <Aviso titulo="No se pudo cargar el archivo">{errorCarga}</Aviso>}

            {resultado && (
              <div className="pila">
                <Aviso tipo={resultado.filas_cargadas > 0 ? 'ok' : 'atencion'} titulo="Resultado de la carga">
                  {resultado.mensaje}
                </Aviso>
                <Contadores cargadas={resultado.filas_cargadas} duplicadas={resultado.filas_duplicadas} invalidas={resultado.filas_invalidas} />
                {Object.keys(resultado.motivos_invalidas).length > 0 && (
                  <div>
                    <p className="grafico-titulo">Motivos de las filas inválidas</p>
                    <table>
                      <tbody>
                        {Object.entries(resultado.motivos_invalidas).map(([motivo, n]) => (
                          <tr key={motivo}>
                            <td>{motivo}</td>
                            <td className="der num">{formato.entero(n)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <p className="ayuda">La base de datos tiene ahora {formato.entero(resultado.total_registros_activos)} registros activos.</p>
                {resultado.error_reentrenamiento && <Aviso titulo="No se pudo entrenar">{resultado.error_reentrenamiento}</Aviso>}
              </div>
            )}
            {resultado?.reentrenamiento && <ResultadoReentrenamiento r={resultado.reentrenamiento} />}

            {!baseVacia && (
              <div className="pila" style={{ borderTop: '1px solid var(--linea)', paddingTop: '1.25rem' }}>
                <div>
                  <h3>Re-entrenar sin cargar un archivo</h3>
                  <p className="ayuda">
                    Entrena una nueva versión con todos los registros de la base y las predicciones que tienen resultado real. Se activa solo si cumple
                    el criterio de calidad.
                  </p>
                </div>
                <label className="casilla">
                  <input type="checkbox" checked={buscar} onChange={(e) => setBuscar(e.target.checked)} disabled={entrenando} />
                  <span>
                    Buscar los mejores hiperparámetros (GridSearchCV)
                    <span className="ayuda" style={{ display: 'block', color: 'var(--tinta-3)' }}>
                      Prueba 24 combinaciones y puede tardar varios minutos. Sin esta opción se usan los hiperparámetros fijos del servicio: los que
                      encontró GridSearchCV en el notebook, ajustados después al probar con el 60 % de los datos (sin early stopping y con 800
                      árboles). Tarda unos segundos.
                    </span>
                  </span>
                </label>
                <div className="acciones">
                  <button className="boton" onClick={entrenarAhora} disabled={entrenando || subiendo}>
                    {entrenando ? 'Entrenando…' : 'Re-entrenar el modelo'}
                  </button>
                </div>
                {errorEntreno && <Aviso titulo="No se pudo entrenar">{errorEntreno}</Aviso>}
                {entreno && <ResultadoReentrenamiento r={entreno} />}
              </div>
            )}
          </div>
        </section>

        <section className="bloque">
          <div className="bloque-titulo">
            <h2>Historial de cargas</h2>
            <p className="num">{formato.entero(activos)} registros en la base</p>
          </div>
          {error && <Aviso titulo="No se pudo leer el historial">{error}</Aviso>}
          {baseVacia && !error ? (
            <div className="vacio">
              <p>Todavía no se cargó ningún archivo.</p>
            </div>
          ) : (
            <div className="tabla-marco">
              <table>
                <thead>
                  <tr>
                    <th>Archivo</th>
                    <th className="der">Enviadas</th>
                    <th className="der">Cargadas</th>
                    <th className="der">Duplicadas</th>
                    <th className="der">Inválidas</th>
                  </tr>
                </thead>
                <tbody>
                  {datasets.map((d) => (
                    <tr key={d.id} style={d.activo ? undefined : { opacity: 0.55 }}>
                      <td>
                        {d.nombre_archivo}
                        <div style={{ color: 'var(--tinta-3)', fontSize: 'var(--t-xs)' }}>
                          {formato.fecha(d.fecha_carga)}
                          {d.activo ? '' : ' · inactivo'}
                        </div>
                      </td>
                      <td className="der num">{formato.entero(d.filas_enviadas)}</td>
                      <td className="der num">{formato.entero(d.filas_cargadas)}</td>
                      <td className="der num">{formato.entero(d.filas_duplicadas)}</td>
                      <td className="der num">{formato.entero(d.filas_invalidas)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  )
}
