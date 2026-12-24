// Remove hidden data, in the browser: app/actions/clean.py.
const LocalClean = {
  DEFAULTS: { details: true , attachments: true , scripts: true , comments: false },
  RISKY: [ "/JavaScript" , "/Launch" , "/Rendition" , "/ImportData" , "/SubmitForm" ],

  risky( pdf , value ) {
    const action = pdf.resolve( value );
    if ( Array.isArray( action ) ) return action.some( ( one ) => this.risky( pdf , one ) );
    return LocalDrawing.isDict( action ) && this.RISKY.includes( pdf.get( action , "/S" ) );
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    if ( !options.details && !options.attachments && !options.scripts && !options.comments ) throw new Error( "nothing_chosen" );
    const pdf = LocalDrawing.open( qpdf , source );
    const { isDict } = LocalDrawing;
    let removed = 0;
    const drop = ( holder , key ) => {
      if ( holder[ key ] === undefined ) return;
      delete holder[ key ];
      pdf.touch( holder );
      removed += 1;
    };
    const root = LocalDrawing.root( pdf );
    const names = pdf.get( root , "/Names" );
    if ( isDict( names ) ) {
      if ( options.attachments ) drop( names , "/EmbeddedFiles" );
      if ( options.scripts ) drop( names , "/JavaScript" );
    }
    for ( const holder of LocalDrawing.dictionaries( pdf ) ) {
      if ( options.details ) {
        if ( pdf.isStream( holder[ "/Metadata" ] ) ) drop( holder , "/Metadata" );
        if ( isDict( pdf.get( holder , "/PieceInfo" ) ) ) drop( holder , "/PieceInfo" );
        if ( pdf.get( holder , "/Type" ) === "/Page" ) drop( holder , "/Thumb" );
      }
      if ( options.attachments && Array.isArray( pdf.get( holder , "/AF" ) ) ) drop( holder , "/AF" );
      if ( options.scripts ) {
        if ( isDict( pdf.get( holder , "/AA" ) ) ) drop( holder , "/AA" );
        for ( const key of [ "/A" , "/OpenAction" , "/Next" ] ) if ( this.risky( pdf , holder[ key ] ) ) drop( holder , key );
      }
    }
    const form = pdf.get( root , "/AcroForm" );
    if ( options.scripts && isDict( form ) ) drop( form , "/XFA" );
    for ( const ref of pdf.pageRefs ) {
      const annots = pdf.get( ref , "/Annots" );
      if ( !Array.isArray( annots ) ) continue;
      const keep = annots.filter( ( one ) => {
        if ( !isDict( pdf.resolve( one ) ) ) return true;
        const kind = pdf.get( one , "/Subtype" );
        return !( options.attachments && kind === "/FileAttachment" ) && !( options.comments && ![ "/Link" , "/Widget" ].includes( kind ) );
      } );
      if ( keep.length === annots.length ) continue;
      removed += annots.length - keep.length;
      pdf.resolve( ref )[ "/Annots" ] = keep;
      pdf.touch( ref );
    }
    const trailer = pdf.objects.trailer.value;
    if ( options.details && trailer[ "/Info" ] !== undefined ) {
      delete trailer[ "/Info" ];
      pdf.trailerChanged = true;
      removed += 1;
    }
    return { pages: await LocalDrawing.save( qpdf , pdf , source , work , hooks , sourceName , "cleaned" ) , removed };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalClean };
