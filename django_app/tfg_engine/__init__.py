"""
Motor de la aplicación Django del TFG (como gt_validation_engine en el Model Monitoring): lee y prepara las salidas
del Sistema 2 para la interfaz, sin importar Django y sin calcular nada nuevo. Las métricas salen de
tfg.comun.rendimiento, los contrastes de tfg.comun.estadistica, las carteras de tfg.comun.libro y el coste de
api_key.coste. Todos los lectores reciben la raíz del modo (datos de prueba o reales) de datos/rutas.py.
"""
